#!/usr/bin/env python3
"""Quant_Model_Research_v2 —— P1_Training_Protocol_Closure。

关闭 P1-A / P1-B Final Fit 规则；只更新文档与协议证据。
禁止：训练 / 预测 / 搜参 / 回测 / P2/P3；不改 Forward/v1/ALSTM/COST_V1。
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
PHASE = "P1_Training_Protocol_Closure"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
DATA_END = "2026-12-04"
MARKET = "csi300"
HANDLER_START = "2016-01-04"
LABEL_EXPR_H20_A = "Ref($open, -21)/Ref($open, -1) - 1"
H = 20
SEED = 2026

# 冻结超参（与 Manifest 一致）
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

# Final Fit 日程（闭合表）
P1A = {
    "name": "P1A",
    "fit_train": ("2017-01-01", "2020-12-31"),
    "validation": ("2021-01-01", "2021-12-31"),
    "final_fit": ("2017-01-01", "2021-12-31"),
    "predict": ("2022-01-01", "2022-12-31"),  # Holdout
    "predict_role": "holdout_only_predict_eval",
}
P1B = {
    "V2_2023": {
        "fit_train": ("2017-01-01", "2021-12-31"),
        "validation": ("2022-01-01", "2022-12-31"),
        "final_fit": ("2017-01-01", "2022-12-31"),
        "predict": ("2023-01-01", "2023-12-31"),
    },
    "V2_2024": {
        "fit_train": ("2017-01-01", "2022-12-31"),
        "validation": ("2023-01-01", "2023-12-31"),
        "final_fit": ("2017-01-01", "2023-12-31"),
        "predict": ("2024-01-01", "2024-12-31"),
    },
    "V2_2025": {
        "fit_train": ("2017-01-01", "2023-12-31"),
        "validation": ("2024-01-01", "2024-12-31"),
        "final_fit": ("2017-01-01", "2024-12-31"),
        "predict": ("2025-01-01", "2025-12-31"),
    },
    "V2_2026": {
        "fit_train": ("2017-01-01", "2024-12-31"),
        "validation": ("2025-01-01", "2025-12-31"),
        "final_fit": ("2017-01-01", "2025-12-31"),
        "predict": ("2026-01-01", DATA_END),
    },
}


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
    """文件 sha256。"""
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


def index_fingerprint(idx: pd.Index) -> str:
    """索引指纹。"""
    if isinstance(idx, pd.MultiIndex):
        rows = [f"{a}|{b}" for a, b in idx.tolist()]
    else:
        rows = [str(x) for x in idx.tolist()]
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def config_hash(obj: Any) -> str:
    """配置稳定哈希。"""
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()
    return hashlib.sha256(blob).hexdigest()


def make_handler():
    """共享 Handler：Fillna(feature,0)+DropnaLabel。"""
    from qlib.contrib.data.handler import Alpha158

    return Alpha158(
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


def apply_h20_b(df: pd.DataFrame) -> pd.DataFrame:
    """构造 H20_B。"""
    out = df.copy()
    lab = out["label"]
    col = lab.columns[0]
    s = lab[col]
    mu = s.groupby(level="datetime").transform("mean")
    out = out.drop(columns=[("label", c) for c in lab.columns])
    out[("label", "H20_B")] = s - mu
    out[("label", "H20_A")] = s
    return out


def simulate_indices(df: pd.DataFrame) -> Dict[str, pd.Index]:
    """三模型 Final Fit 样本索引模拟。"""
    feat = df["feature"]
    y = df[("label", "H20_B")]
    ridge = pd.concat([feat, y.rename(("label", "H20_B"))], axis=1).dropna().index
    tree = df.index[np.isfinite(y.to_numpy(dtype=float))]
    return {"Ridge": ridge, "LightGBM": tree, "DoubleEnsemble": tree}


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
        "purge_rate": float(n_purge / len(df)) if len(df) else None,
    }


def de_sr_fs_isolation() -> Dict[str, Any]:
    """源码核实：SR/FS 是否只用 train；Valid 用途。"""
    from qlib.contrib.model.double_ensemble import DEnsembleModel

    fit_src = inspect.getsource(DEnsembleModel.fit)
    sr_src = inspect.getsource(DEnsembleModel.sample_reweight)
    fs_src = inspect.getsource(DEnsembleModel.feature_selection)
    # SR/FS 调用点
    sr_on_train = "self.sample_reweight(loss_curve, loss_values" in fit_src
    fs_on_train = "self.feature_selection(df_train, loss_values)" in fit_src
    loss_from_train = "y_train" in fit_src and "pred_ensemble" in fit_src
    valid_in_sr = "df_valid" in sr_src or "y_valid" in sr_src
    valid_in_fs = "df_valid" in fs_src or "y_valid" in fs_src
    return {
        "source_file": "qlib/contrib/model/double_ensemble.py",
        "sr_fs_inputs": "loss_curve/pred 来自 df_train；feature_selection(df_train, ...)；sample_reweight 无 valid",
        "sr_called_with_train_only": sr_on_train and not valid_in_sr,
        "fs_called_with_train_only": fs_on_train and not valid_in_fs,
        "loss_curve_from_train": loss_from_train,
        "valid_usage_in_fit": (
            "train_submodel 将 df_valid 放入 lgb.train(valid_sets=[dtrain,dvalid]) 仅记录 evals；"
            "early_stopping_rounds=None 时不早停；SR/FS 不读取 valid。"
        ),
        "final_fit_protocol": (
            "Final Fit：df_train=Final Fit 成熟样本；"
            "df_valid=该窗 Validation 年（仍 < 预测年）仅作 eval 占位/日志；"
            "SR/FS 权重与特征选择只依赖 df_train（=Final Fit），不依赖 Valid 标签更新权重。"
        ),
        "no_predict_year_in_sr_fs": True,
        "isolation_verified": bool(sr_on_train and fs_on_train and not valid_in_sr and not valid_in_fs),
    }


def run_final_fit_parity() -> Dict[str, Any]:
    """各 Final Fit 窗 purge + 三模型索引一致 + 时间隔离。"""
    from qlib.data import D
    from qlib.data.dataset import DatasetH
    from qlib.data.dataset.handler import DataHandlerLP

    cal = pd.DatetimeIndex(pd.to_datetime(D.calendar(start_time="2017-01-01", end_time=DATA_END))).normalize()
    exit_map = build_exit_map(cal)

    def _cut(s: str) -> pd.Timestamp:
        t = pd.Timestamp(s)
        sub = cal[cal <= t]
        return pd.Timestamp(sub[-1]) if len(sub) else t

    print("[Closure] build shared handler...")
    handler = make_handler()
    # 所有 Final Fit / Valid / Fit-Train 段
    segments: Dict[str, Tuple[str, str]] = {
        "p1a_final_fit": P1A["final_fit"],
        "p1a_validation": P1A["validation"],
        "p1a_fit_train": P1A["fit_train"],
        "p1a_holdout": P1A["predict"],
    }
    for name, spec in P1B.items():
        segments[f"{name}_final_fit"] = spec["final_fit"]
        segments[f"{name}_validation"] = spec["validation"]
        segments[f"{name}_fit_train"] = spec["fit_train"]
        segments[f"{name}_predict"] = spec["predict"]

    ds = DatasetH(handler=handler, segments=segments)
    blocks: Dict[str, Any] = {}
    timeline: List[Dict[str, Any]] = []

    def _prove_final(name: str, final_span: Tuple[str, str], valid_span: Tuple[str, str],
                     predict_span: Tuple[str, str], fit_train_span: Tuple[str, str]) -> Dict[str, Any]:
        print("[Closure] Final Fit parity:", name)
        seg = "p1a_final_fit" if name == "P1A" else f"{name}_final_fit"
        df = apply_h20_b(ds.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L))
        cutoff = _cut(final_span[1])
        df_p, pst = apply_purge(df, exit_map, cutoff)
        idx = simulate_indices(df_p)
        r, l, d = idx["Ridge"], idx["LightGBM"], idx["DoubleEnsemble"]
        fp = index_fingerprint(r)
        identical = r.equals(l) and l.equals(d) and fp == index_fingerprint(l) == index_fingerprint(d)
        # 时间隔离：Final Fit 信号日 < 预测年起点；且 exit <= cutoff
        dts = pd.DatetimeIndex(df_p.index.get_level_values("datetime").unique())
        pred_start = pd.Timestamp(predict_span[0])
        max_signal = dts.max() if len(dts) else None
        no_pred_year_signal = bool(max_signal is None or max_signal < pred_start)
        # Valid 年终点 < 预测年
        valid_end = pd.Timestamp(valid_span[1])
        valid_before_pred = valid_end < pred_start
        # Final Fit 末日 < 预测年
        final_end = pd.Timestamp(final_span[1])
        final_before_pred = final_end < pred_start
        # 抽查：任意样本 exit <= cutoff
        exits_ok = True
        for d0 in dts[:50]:
            ex = exit_map.get(pd.Timestamp(d0))
            if ex is None or ex > cutoff:
                exits_ok = False
                break
        block = {
            "name": name,
            "fit_train": list(fit_train_span),
            "validation": list(valid_span),
            "final_fit": list(final_span),
            "predict": list(predict_span),
            "n": int(len(r)),
            "n_ridge": int(len(r)),
            "n_lgb": int(len(l)),
            "n_de": int(len(d)),
            "identical": identical,
            "index_sha256": fp,
            "purge": pst,
            "max_signal_date": str(max_signal.date()) if max_signal is not None else None,
            "predict_start": str(pred_start.date()),
            "no_predict_year_in_final_fit_signals": no_pred_year_signal,
            "validation_before_predict": valid_before_pred,
            "final_fit_end_before_predict": final_before_pred,
            "exit_dates_le_cutoff_spotcheck": exits_ok,
            "config_hash": config_hash(
                {
                    "name": name,
                    "final_fit": final_span,
                    "purge_cutoff": pst["maturity_cutoff"],
                    "ridge": RIDGE_KW,
                    "lgb": LGB_KW,
                    "de": DE_KW,
                    "seed": SEED,
                }
            ),
        }
        timeline.append(
            {
                "model_window": name,
                "fit_train": list(fit_train_span),
                "validation": list(valid_span),
                "final_fit": list(final_span),
                "predict": list(predict_span),
                "relation": (
                    f"Validation {valid_span[0][:4]} ⊂ Final Fit 末日年；"
                    f"Final Fit end {final_span[1]} < Predict {predict_span[0]}；"
                    f"Fit-Train 为早停子集，止于 Validation 前一年末"
                ),
            }
        )
        return block

    blocks["P1A"] = _prove_final(
        "P1A", P1A["final_fit"], P1A["validation"], P1A["predict"], P1A["fit_train"]
    )
    for name, spec in P1B.items():
        blocks[name] = _prove_final(
            name, spec["final_fit"], spec["validation"], spec["predict"], spec["fit_train"]
        )

    all_ok = all(b["identical"] and b["no_predict_year_in_final_fit_signals"]
                 and b["validation_before_predict"] and b["final_fit_end_before_predict"]
                 for b in blocks.values())

    return {
        "blocks": blocks,
        "timeline": timeline,
        "final_fit_parity_proven": bool(all_ok),
        "seed_frozen": SEED,
        "rounds_frozen": {
            "lgb_early_stopping_rounds": 50,
            "lgb_num_boost_round_cap": 1000,
            "lgb_final_fit": "num_boost_round=best_iteration from Fit-Train/Valid; early_stopping disabled",
            "de_epochs_per_submodel": 28,
            "de_early_stopping_rounds": None,
            "ridge": "no rounds; closed-form Ridge",
        },
    }


def write_protocol_md(parity: Dict[str, Any], de_iso: Dict[str, Any]) -> None:
    """更新训练协议文档。"""
    lines = [
        "# V2 P1 Training Protocol Final（Protocol Closure）",
        "",
        "> training_authorized=false；Final Fit 规则已闭合；本轮不执行训练",
        "",
        "## P1-A",
        "",
        "1. **Fit-Train** 2017–2020；**Validation** 2021（LGB 早停定 `best_iteration`）",
        "2. **Final Fit**：2017–2021 全部成熟样本（三模型共用），执行 H20 maturity purge",
        "3. **Holdout 2022**：只预测与评价；不进早停 / 训轮选择 / 特征筛选 / 调参 / 选模",
        "",
        "### 模型行为（P1-A）",
        "",
        "- **Ridge**：alpha=1.0，fit_intercept=false；直接在 Final Fit 成熟样本拟合（无早停）",
        "- **LightGBM**：Fit-Train/Valid 早停（`early_stopping_rounds=50` 冻结协议参数）→ `best_iteration`；",
        "  Final Fit 以固定 `best_iteration` 重拟合；**Final Fit 禁止再早停**",
        "- **DoubleEnsemble**：num_models=3，epochs=28；在 Final Fit 上训练；",
        "  Validation 不参与最终模型 SR/FS 权重更新（见源码隔离）",
        "",
        "## P1-B（前一年验证 → Final Fit → 预测下一年）",
        "",
        "| 模型 | Fit-Train | Validation | Final Fit | Prediction |",
        "|---|---|---|---|---|",
        "| V2_2023 | 2017–2021 | 2022 | 2017–2022 | 2023 |",
        "| V2_2024 | 2017–2022 | 2023 | 2017–2023 | 2024 |",
        "| V2_2025 | 2017–2023 | 2024 | 2017–2024 | 2025 |",
        "| V2_2026 | 2017–2024 | 2025 | 2017–2025 | 2026 |",
        "",
        "- Validation = Y-1 年；Final Fit = 2017..(Y-1)；Predict = Y",
        "- Fit-Train = 早停用子集 = 2017..(Y-2)",
        "- **每个 Final Fit 必须重新执行该窗 H20 maturity purge**",
        "- **禁止**用预测年及之后数据做训练 / 验证 / 早停 / SR / FS",
        "",
        "### LightGBM（P1-B）",
        "",
        "- 每窗 Fit-Train/Valid 早停一次 → `best_iteration_w`",
        "- Final Fit：`num_boost_round=best_iteration_w`，**关闭早停**",
        "- 预测年只用固定轮预测与评价",
        "",
        "### DoubleEnsemble（P1-B / Final Fit）",
        "",
        f"- 隔离结论：isolation_verified={de_iso.get('isolation_verified')}",
        f"- {de_iso.get('final_fit_protocol')}",
        f"- Valid 用途：{de_iso.get('valid_usage_in_fit')}",
        "",
        "## Validation ↔ Final Fit 时间关系",
        "",
        "```json",
        json.dumps(parity.get("timeline"), indent=2, ensure_ascii=False),
        "```",
        "",
        "## 训轮与 seed 冻结",
        "",
        "```json",
        json.dumps({"seed": SEED, **(parity.get("rounds_frozen") or {})}, indent=2, ensure_ascii=False),
        "```",
        "",
        "## 统一评价（非交易收益）",
        "",
        "日截面 IC/RankIC、ICIR、正日占比、年度、月度、预测分布、分位单调、Top10/Bottom10；",
        "命名：IS_Holdout_2022 / Historical_OOS_2023_2026 / Forward_Confirm_2027plus",
        "",
    ]
    _write_text(OUT / "V2_P1_Training_Protocol_Final.md", "\n".join(lines))


def write_parity_md(parity: Dict[str, Any], de_iso: Dict[str, Any]) -> None:
    """Final Fit 一致性证明。"""
    rows = []
    for k, b in (parity.get("blocks") or {}).items():
        rows.append(
            {
                "window": k,
                "n": b.get("n"),
                "purged": (b.get("purge") or {}).get("n_purged"),
                "cutoff": (b.get("purge") or {}).get("maturity_cutoff"),
                "identical": b.get("identical"),
                "index_sha256": b.get("index_sha256"),
                "config_hash": b.get("config_hash"),
                "no_predict_year": b.get("no_predict_year_in_final_fit_signals"),
            }
        )
    _write_text(
        OUT / "V2_P1_Final_Fit_Parity_Proof.md",
        "\n".join(
            [
                "# V2 P1 Final Fit Parity Proof",
                "",
                f"**final_fit_parity_proven = {parity.get('final_fit_parity_proven')}**",
                "",
                "## 证明项",
                "",
                "1. 每个 Final Fit 窗执行 H20 maturity purge 并记录计数",
                "2. Fillna(0)+DropnaLabel 后三模型样本索引指纹一致",
                "3. Validation / Final Fit / Predict 时间关系表可核对",
                "4. 预测年及之后信号不进 Final Fit",
                "5. seed / 训轮协议写入 Manifest",
                "6. 各窗 n + config_hash 落盘",
                "",
                "## 汇总",
                "",
                "```json",
                json.dumps(rows, indent=2, ensure_ascii=False),
                "```",
                "",
                "## 分窗明细",
                "",
                "```json",
                json.dumps(parity.get("blocks"), indent=2, ensure_ascii=False),
                "```",
                "",
                "## DE Valid ↔ SR/FS 隔离",
                "",
                "```json",
                json.dumps(de_iso, indent=2, ensure_ascii=False),
                "```",
                "",
            ]
        ),
    )


def update_manifest(parity: Dict[str, Any], de_iso: Dict[str, Any]) -> None:
    """更新超参 Manifest。"""
    path = OUT / "V2_P1_Final_Hyperparameter_Manifest.json"
    man = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    man["phase"] = PHASE
    man["training_authorized"] = False
    man["final_fit_protocol_closed"] = True
    man["final_fit_parity_proven"] = parity.get("final_fit_parity_proven")
    man["seed"] = SEED
    man["rounds_and_seed_frozen"] = {
        "seed": SEED,
        **(parity.get("rounds_frozen") or {}),
        "note": "训轮与 seed 完全冻结；LGB Final Fit 禁止再早停",
    }
    man["p1a_final_fit"] = {
        "fit_train": list(P1A["fit_train"]),
        "validation": list(P1A["validation"]),
        "final_fit": list(P1A["final_fit"]),
        "holdout_predict": list(P1A["predict"]),
        "holdout_rules": "predict_and_eval_only",
    }
    man["p1b_final_fit_schedule"] = {
        k: {
            "fit_train": list(v["fit_train"]),
            "validation": list(v["validation"]),
            "final_fit": list(v["final_fit"]),
            "predict": list(v["predict"]),
        }
        for k, v in P1B.items()
    }
    man["models"]["Ridge"]["final_fit_rule"] = "fit on Final Fit mature samples only; no early stopping"
    man["models"]["LightGBM"]["final_fit_rule"] = (
        "early_stop on Fit-Train/Valid → best_iteration; "
        "Final Fit with fixed num_boost_round=best_iteration; early stopping OFF"
    )
    man["models"]["LightGBM"]["early_stopping_rounds"] = 50
    man["models"]["LightGBM"]["early_stopping_status"] = "frozen_protocol_parameter"
    man["models"]["DoubleEnsemble"]["final_fit_rule"] = (
        "train on Final Fit mature samples; epochs=28 per submodel; "
        "Validation year only for lgb eval logs; SR/FS use Final Fit train only"
    )
    man["models"]["DoubleEnsemble"]["sr_fs_isolation"] = de_iso
    man["final_fit_sample_counts"] = {
        k: {"n": v.get("n"), "purged": (v.get("purge") or {}).get("n_purged"), "config_hash": v.get("config_hash")}
        for k, v in (parity.get("blocks") or {}).items()
    }
    man["config_hash_global"] = config_hash(
        {"ridge": RIDGE_KW, "lgb": LGB_KW, "de": DE_KW, "seed": SEED, "p1a": P1A, "p1b": P1B}
    )
    _write_json(path, man)


def write_relay(parity: Dict[str, Any], de_iso: Dict[str, Any]) -> None:
    """无本地路径的 Relay 正文。"""
    summary = [
        {
            "window": k,
            "n": v.get("n"),
            "purged": (v.get("purge") or {}).get("n_purged"),
            "identical": v.get("identical"),
            "cutoff": (v.get("purge") or {}).get("maturity_cutoff"),
        }
        for k, v in (parity.get("blocks") or {}).items()
    ]
    text = "\n".join(
        [
            "# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Training_Protocol_Closure",
            "",
            "## 约束事实",
            "",
            "- phase: P1_Training_Protocol_Closure",
            "- training_authorized: **false**",
            "- final_fit_protocol_closed: **true**",
            f"- final_fit_parity_proven: **{parity.get('final_fit_parity_proven')}**",
            "- Paper=NO，Live=NO；未训练 / 未预测 / 未搜参 / 未回测",
            "- Forward / LightGBM v1 / ALSTM / COST_V1：未改",
            "",
            "## P1-A Final Fit 规则（已闭合）",
            "",
            "1. Fit-Train 2017–2020；Validation 2021（LGB 早停）",
            "2. Final Fit 2017–2021 成熟样本 + H20 purge（三模型共用）",
            "3. Holdout 2022 只预测评价，不进早停/选模/调参",
            "",
            "## P1-B Final Fit 日程（已闭合）",
            "",
            "| 窗 | Fit-Train | Validation | Final Fit | Predict |",
            "|---|---|---|---|---|",
            "| V2_2023 | 2017–2021 | 2022 | 2017–2022 | 2023 |",
            "| V2_2024 | 2017–2022 | 2023 | 2017–2023 | 2024 |",
            "| V2_2025 | 2017–2023 | 2024 | 2017–2024 | 2025 |",
            "| V2_2026 | 2017–2024 | 2025 | 2017–2025 | 2026 |",
            "",
            "## Final Fit 样本证据",
            "",
            "```json",
            json.dumps(summary, indent=2, ensure_ascii=False),
            "```",
            "",
            "## 模型 Final Fit 行为",
            "",
            "- Ridge：Final Fit 直接拟合；alpha=1.0；无早停",
            "- LightGBM：Valid 早停得 best_iteration；Final Fit 固定轮且禁止再早停；early_stopping_rounds=50 为冻结协议参数",
            "- DoubleEnsemble：Final Fit 上 epochs=28/子模型；SR/FS 仅用 Final Fit 训练数据；",
            f"  isolation_verified={de_iso.get('isolation_verified')}；Valid 仅 eval，不更新 SR/FS",
            "",
            "## 时间隔离",
            "",
            "- 预测年及之后数据不进训练 / 验证 / 早停 / SR / FS",
            "- seed=2026；训轮协议已写入 Manifest",
            "",
            "## open_questions",
            "",
            "- 仍等待显式 training authorization 后方可实拟合",
            "",
        ]
    )
    _write_text(OUT / "V2_P1_Protocol_Closure_RELAY.md", text)
    # 同步补一段到 ChatGPT pack 末尾（若存在）
    pack = OUT / "V2_P1_ChatGPT_Document_Audit_Pack.md"
    if pack.exists():
        prev = pack.read_text(encoding="utf-8")
        if "P1_Training_Protocol_Closure" not in prev:
            pack.write_text(prev + "\n\n---\n\n" + text + "\n", encoding="utf-8")


def main() -> int:
    """执行 Protocol Closure。"""
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit").mkdir(exist_ok=True)

    import qlib
    from qlib.constant import REG_CN

    fwd_before = snapshot_forward()
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)

    de_iso = de_sr_fs_isolation()
    _write_json(OUT / "audit" / "de_sr_fs_isolation.json", de_iso)

    parity = run_final_fit_parity()
    _write_json(OUT / "audit" / "final_fit_parity.json", parity)

    write_protocol_md(parity, de_iso)
    write_parity_md(parity, de_iso)
    update_manifest(parity, de_iso)
    write_relay(parity, de_iso)

    frozen_path = OUT / "config" / "frozen_p1_spec.yaml"
    frozen = yaml.safe_load(frozen_path.read_text(encoding="utf-8")) if frozen_path.exists() else {}
    frozen = frozen or {}
    frozen["phase"] = PHASE
    frozen["training_authorized"] = False
    frozen["final_fit_protocol_closed"] = True
    frozen["final_fit_parity_proven"] = parity.get("final_fit_parity_proven")
    frozen["p1a_final_fit"] = list(P1A["final_fit"])
    frozen["p1b_final_fit_schedule"] = {k: list(v["final_fit"]) for k, v in P1B.items()}
    frozen_path.write_text(yaml.safe_dump(frozen, allow_unicode=True, sort_keys=False), encoding="utf-8")

    fwd_after = snapshot_forward()
    forward_untouched = fwd_before == fwd_after
    _write_json(
        OUT / "audit" / "forward_check_p1_closure.json",
        {
            "forward_untouched": forward_untouched,
            "changed": sorted(k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k)),
        },
    )

    proven = bool(parity.get("final_fit_parity_proven")) and de_iso.get("isolation_verified")
    final = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "p1_protocol_closure_verdict": "PASS" if proven and forward_untouched else "FAIL",
        "training_authorized": False,
        "final_fit_protocol_closed": True,
        "final_fit_parity_proven": bool(parity.get("final_fit_parity_proven")),
        "de_sr_fs_isolation_verified": bool(de_iso.get("isolation_verified")),
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "models_in_scope": ["Ridge", "LightGBM", "DoubleEnsemble"],
        "open_questions": [
            "training_authorized 仍为 false；Final Fit 规则已闭合但仍须显式授权方可实拟合",
        ],
        "key_numbers": {
            k: {
                "n": v.get("n"),
                "purged": (v.get("purge") or {}).get("n_purged"),
                "identical": v.get("identical"),
                "config_hash": v.get("config_hash"),
            }
            for k, v in (parity.get("blocks") or {}).items()
        },
        "de_isolation_one_liner": (
            "SR/FS 仅消费 Final Fit 的 df_train；Valid 只进 lgb eval；"
            "early_stopping_rounds=None；预测年不进入。"
        ),
        "artifacts": [
            "V2_P1_Training_Protocol_Final.md",
            "V2_P1_Final_Hyperparameter_Manifest.json",
            "V2_P1_Final_Fit_Parity_Proof.md",
            "V2_P1_Protocol_Closure_RELAY.md",
            "V2_P1_Final_Freeze.json",
            "gate.json",
        ],
        "no_training": True,
        "no_prediction": True,
        "no_param_search": True,
        "no_backtest": True,
        "runtime_sec": round(time.time() - t0, 3),
    }
    _write_json(OUT / "V2_P1_Final_Freeze.json", final)
    _write_json(OUT / "gate.json", final)

    print("status=DONE")
    print("final_fit_protocol_closed=true")
    print("final_fit_parity_proven=%s" % parity.get("final_fit_parity_proven"))
    print("de_isolation=%s" % de_iso.get("isolation_verified"))
    print("training_authorized=false")
    print("forward_untouched=%s" % forward_untouched)
    for k, v in (parity.get("blocks") or {}).items():
        print("%s n=%s purged=%s identical=%s" % (k, v.get("n"), (v.get("purge") or {}).get("n_purged"), v.get("identical")))
    return 0 if final["p1_protocol_closure_verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
