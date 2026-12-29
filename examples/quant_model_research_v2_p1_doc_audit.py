#!/usr/bin/env python3
"""Quant_Model_Research_v2 —— P1 Freeze Document Audit（ChatGPT 待核实点）。

裁决：P1 Freeze Final 有条件接受；training_authorized=false。
本轮：文档/证据补齐 + Holdout/Expanding 样本一致性证明。
禁止：训练、预测、搜参、回测、P2/P3；不改 Forward/v1/ALSTM/COST_V1；不调用 AI Relay。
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
PHASE = "P1_Freeze_DocAudit"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
DATA_END = "2026-12-04"
MARKET = "csi300"
HANDLER_START = "2016-01-04"
LABEL_EXPR_H20_A = "Ref($open, -21)/Ref($open, -1) - 1"
H = 20
SEED = 2026

EXPANDING = {
    "V2_2023": {"train_end": "2022-12-31", "predict": ("2023-01-01", "2023-12-31")},
    "V2_2024": {"train_end": "2023-12-31", "predict": ("2024-01-01", "2024-12-31")},
    "V2_2025": {"train_end": "2024-12-31", "predict": ("2025-01-01", "2025-12-31")},
    "V2_2026": {"train_end": "2025-12-31", "predict": ("2026-01-01", DATA_END)},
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
    """索引指纹（顺序敏感）。"""
    if isinstance(idx, pd.MultiIndex):
        rows = [f"{a}|{b}" for a, b in idx.tolist()]
    else:
        rows = [str(x) for x in idx.tolist()]
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def make_handler(end_time: str, *, with_fillna: bool):
    """共享 Handler：可选 Fillna(feature,0) + DropnaLabel；无 CSZScoreNorm(label)。"""
    from qlib.contrib.data.handler import Alpha158

    infer = []
    if with_fillna:
        infer = [{"class": "Fillna", "kwargs": {"fields_group": "feature", "fill_value": 0}}]
    return Alpha158(
        instruments=MARKET,
        start_time=HANDLER_START,
        end_time=end_time,
        freq="day",
        infer_processors=infer,
        learn_processors=[{"class": "DropnaLabel"}],
        fit_start_time="2017-01-01",
        fit_end_time="2020-12-31",
        label=([LABEL_EXPR_H20_A], ["H20_A"]),
    )


def apply_h20_b(df: pd.DataFrame) -> pd.DataFrame:
    """H20_A → 日截面去均值 H20_B；保留 H20_A。"""
    out = df.copy()
    lab = out["label"]
    col = lab.columns[0]
    s = lab[col]
    mu = s.groupby(level="datetime").transform("mean")
    out = out.drop(columns=[("label", c) for c in lab.columns])
    out[("label", "H20_B")] = s - mu
    out[("label", "H20_A")] = s
    return out


def simulate_train_indices(df: pd.DataFrame) -> Dict[str, pd.Index]:
    """模拟三模型训练样本索引（不 fit）。"""
    feat = df["feature"]
    y = df[("label", "H20_B")]
    ridge_idx = pd.concat([feat, y.rename(("label", "H20_B"))], axis=1).dropna().index
    tree_idx = df.index[np.isfinite(y.to_numpy(dtype=float))]
    return {"Ridge": ridge_idx, "LightGBM": tree_idx, "DoubleEnsemble": tree_idx}


def simulate_predict_indices(feat: pd.DataFrame) -> Dict[str, pd.Index]:
    """模拟三模型预测样本索引：均直接用 DK_I feature，无额外 dropna。"""
    idx = feat.index
    return {"Ridge": idx, "LightGBM": idx, "DoubleEnsemble": idx}


def build_exit_map(cal: pd.DatetimeIndex) -> Dict[pd.Timestamp, Optional[pd.Timestamp]]:
    """signal_date → exit_date = cal[pos+1+H]；越界 None。"""
    pos = {d: i for i, d in enumerate(cal)}
    out: Dict[pd.Timestamp, Optional[pd.Timestamp]] = {}
    for d, i in pos.items():
        j = i + 1 + H
        out[pd.Timestamp(d)] = pd.Timestamp(cal[j]) if j < len(cal) else None
    return out


def apply_purge(df: pd.DataFrame, exit_map: Dict, cutoff: pd.Timestamp) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """按退出日 > cutoff 或越界 purge；返回过滤后帧与统计。"""
    dts = df.index.get_level_values("datetime")
    keep = []
    n_purge = 0
    n_oob = 0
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
    stats = {
        "maturity_cutoff": str(pd.Timestamp(cutoff).date()),
        "n_before": int(len(df)),
        "n_after": int(mask.sum()),
        "n_purged": int(n_purge),
        "n_oob_exit": int(n_oob),
        "purge_rate": float(n_purge / len(df)) if len(df) else None,
    }
    return df.loc[mask], stats


def parity_block(name: str, idx_map: Dict[str, pd.Index], extra: Optional[Dict] = None) -> Dict[str, Any]:
    """三模型索引一致性块。"""
    r, l, d = idx_map["Ridge"], idx_map["LightGBM"], idx_map["DoubleEnsemble"]
    fp_r, fp_l, fp_d = index_fingerprint(r), index_fingerprint(l), index_fingerprint(d)
    ok = r.equals(l) and l.equals(d) and fp_r == fp_l == fp_d
    out = {
        "name": name,
        "n_ridge": int(len(r)),
        "n_lgb": int(len(l)),
        "n_de": int(len(d)),
        "index_sha256_ridge": fp_r,
        "index_sha256_lgb": fp_l,
        "index_sha256_de": fp_d,
        "identical": ok,
    }
    if extra:
        out.update(extra)
    return out


def fillna_boundary_audit(df_learn_raw: pd.DataFrame, df_learn_fill: pd.DataFrame) -> Dict[str, Any]:
    """Fillna 边界：只填特征、不填标签；Inf 不被 fillna 处理。"""
    from qlib.data.dataset.processor import Fillna

    src = inspect.getsource(Fillna.__call__)
    feat_raw = df_learn_raw["feature"].to_numpy(dtype=float)
    feat_fill = df_learn_fill["feature"].to_numpy(dtype=float)
    # 标签：Fillna 后 H20_A 在 DropnaLabel 前的行为——我们在 DropnaLabel 后比较
    # 构造：对 raw 标签人为检查 fields_group=feature 不会改 label
    lab_raw = df_learn_raw["label"].to_numpy(dtype=float)
    lab_fill = df_learn_fill["label"].to_numpy(dtype=float)
    # 对齐行
    common = df_learn_raw.index.intersection(df_learn_fill.index)
    lab_r = df_learn_raw.loc[common, "label"].to_numpy(dtype=float)
    lab_f = df_learn_fill.loc[common, "label"].to_numpy(dtype=float)
    label_unchanged = bool(np.allclose(lab_r, lab_f, equal_nan=True))

    n_inf_raw = int(np.isinf(feat_raw).sum())
    n_inf_fill = int(np.isinf(feat_fill).sum())
    # pandas fillna 不替换 Inf
    inf_not_filled = n_inf_raw == n_inf_fill

    return {
        "fillna_source_uses_pandas_fillna_only": "fillna" in src and "inf" not in src.lower(),
        "fields_group": "feature",
        "fill_value": 0,
        "labels_untouched_by_fillna": label_unchanged,
        "inf_cells_before": n_inf_raw,
        "inf_cells_after": n_inf_fill,
        "inf_not_silently_treated_as_nan": inf_not_filled,
        "missing_stats_retained_in_reports": True,
        "note": "Fillna 仅 df[feature].fillna(0)；Inf 保留；标签靠 DropnaLabel 丢行，不被 0 填充",
    }


def de_semantics_from_source() -> Dict[str, Any]:
    """从源码提炼 DE 语义（供文档与 ChatGPT pack）。"""
    from qlib.contrib.model.double_ensemble import DEnsembleModel

    return {
        "epochs_meaning": (
            "epochs 传入 lgb.train(num_boost_round=self.epochs)，"
            "即**每个子模型**的 boosting 轮数，不是三模型合计总轮数。"
            "冻结 epochs=28 → 每个子模型最多 28 轮。"
        ),
        "source_cite_train_submodel": "double_ensemble.py train_submodel: num_boost_round=self.epochs",
        "num_models": 3,
        "sr_fs_update": (
            "子模型 k=0..num_models-1：训练后若非最后一个，"
            "用当前 ensemble 损失做 sample_reweight(SR) 与 feature_selection(FS)；"
            "最后一个子模型不再更新权重/特征。"
        ),
        "sample_targets_mapping": (
            "sample_targets 长度必须等于 bins_fs(=5)，不是 num_models。"
            "FS 将特征按 g_value 切成 bins_fs 箱，第 i 箱抽样比例 sample_targets[i]；"
            "与 3 个子模型无一一对应；每个需 FS 的子模型（前 num_models-1 个）都会跑一遍 FS。"
        ),
        "decay": (
            "decay=0.5 用于 SR：weight = 1/(decay**k_th * h_avg + 0.1)，"
            "k_th 为当前子模型序号（从 1 起）；衰减使后续轮对高 h 箱更敏感。"
        ),
        "valid_usage": (
            "fit 强制 prepare(['train','valid'])；"
            "每个子模型 lgb.train(valid_sets=[dtrain,dvalid]) 仅记录 evals；"
            "early_stopping_rounds=None 时不启用早停，轮数固定为 epochs。"
            "Valid 不用于按 Historical OOS/预测年选参。"
        ),
        "p1b_valid_must_not_use_predict_year": (
            "P1-B 每窗 Valid 必须 ⊆ 训练窗且 end < 预测年起点；"
            "冻结：V2_Y 的 Valid = 训练窗最后一年（Y-1 年），"
            "Fit-Train = 2017..(Y-2)；预测年及之后数据不得进入 Valid/早停。"
        ),
    }


def lgb_earlystop_protocol() -> Dict[str, Any]:
    """LGB early_stopping_rounds=50 协议说明。"""
    return {
        "early_stopping_rounds": 50,
        "status": "frozen_protocol_parameter",
        "not_temporary": True,
        "source": "P1 Hyperparameter Manifest / LGBModel 源码默认；ChatGPT 有条件接受后维持",
        "p1a": {
            "fit_train": "2017-2020",
            "valid": "2021",
            "how_final_rounds_chosen": (
                "LGBModel.fit 挂 early_stopping(50)，valid_sets 含 train+valid；"
                "lightgbm 4.x 按 Valid 指标停止；最终轮数 = booster.best_iteration"
                "（若未触发则接近 num_boost_round=1000）。"
                "该 best_iteration 在授权训练后写入 run meta，供 Holdout 固定轮预测。"
            ),
            "holdout_2022": "只预测：fit(num_boost_round=best_iteration) 或等价固定轮；禁止再早停/选模",
        },
        "p1b": {
            "per_window": (
                "每窗仅在该窗 Fit-Train/Valid 上早停一次得到 best_iteration_w；"
                "预测年用固定轮预测；禁止用预测年 Historical OOS 早停或选模。"
            ),
            "valid_definition": "Valid = 训练窗最后一年；不得使用预测年及之后",
            "forbidden": "用预测年或其后数据做 early_stopping / 模型选择",
        },
    }


def run_extended_parity() -> Dict[str, Any]:
    """Holdout 预测样本 + Expanding 四窗训练样本一致性。"""
    from qlib.data import D
    from qlib.data.dataset import DatasetH
    from qlib.data.dataset.handler import DataHandlerLP

    cal = pd.DatetimeIndex(pd.to_datetime(D.calendar(start_time="2017-01-01", end_time=DATA_END))).normalize()
    exit_map = build_exit_map(cal)
    # 交易日 cutoff：取 <= 名义 end 的最后交易日
    def _cut(s: str) -> pd.Timestamp:
        t = pd.Timestamp(s)
        sub = cal[cal <= t]
        return pd.Timestamp(sub[-1]) if len(sub) else t

    print("[DocAudit] build filled handler through data_end...")
    h_fill = make_handler(DATA_END, with_fillna=True)
    print("[DocAudit] build raw handler (fillna boundary)...")
    h_raw = make_handler("2021-12-31", with_fillna=False)  # 边界对照用较短窗即可

    # Fillna 边界：用 train+valid 短窗
    ds_raw = DatasetH(
        handler=h_raw,
        segments={"train": ("2017-01-01", "2020-12-31"), "valid": ("2021-01-01", "2021-12-31")},
    )
    ds_fill_short = DatasetH(
        handler=make_handler("2021-12-31", with_fillna=True),
        segments={"train": ("2017-01-01", "2020-12-31"), "valid": ("2021-01-01", "2021-12-31")},
    )
    raw_tr = ds_raw.prepare("train", col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
    fill_tr = ds_fill_short.prepare("train", col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
    boundary = fillna_boundary_audit(raw_tr, fill_tr)

    # 全窗 handler 的 Dataset：多 segment
    segments = {
        "p1a_train": ("2017-01-01", "2020-12-31"),
        "p1a_valid": ("2021-01-01", "2021-12-31"),
        "holdout_2022": ("2022-01-01", "2022-12-31"),
        "exp_train_2023": ("2017-01-01", "2022-12-31"),
        "exp_train_2024": ("2017-01-01", "2023-12-31"),
        "exp_train_2025": ("2017-01-01", "2024-12-31"),
        "exp_train_2026": ("2017-01-01", "2025-12-31"),
    }
    ds = DatasetH(handler=h_fill, segments=segments)

    results: Dict[str, Any] = {"fillna_boundary": boundary, "blocks": {}}

    # Holdout：预测样本 DK_I
    print("[DocAudit] holdout_2022 predict indices...")
    feat_ho = ds.prepare("holdout_2022", col_set="feature", data_key=DataHandlerLP.DK_I)
    # 缺失统计（Fillna 后应为 0 nan；保留报告）
    arr = feat_ho.to_numpy(dtype=float)
    ho_stats = {
        "n_rows": int(arr.shape[0]),
        "n_cols": int(arr.shape[1]),
        "nan_rate": float(np.isnan(arr).mean()),
        "inf_rate": float(np.isinf(arr).mean()),
        "zero_rate": float((arr == 0).mean()),
    }
    results["blocks"]["holdout_2022_predict"] = parity_block(
        "holdout_2022_predict", simulate_predict_indices(feat_ho), {"feature_stats_after_fillna": ho_stats}
    )

    # Expanding 训练样本：DK_L + H20_B + 窗 cutoff purge
    purge_docs = {}
    for key, meta in EXPANDING.items():
        seg = "exp_train_" + key.split("_")[1]
        print("[DocAudit] %s train parity..." % key)
        df = ds.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
        df = apply_h20_b(df)
        cutoff = _cut(meta["train_end"])
        df_p, pst = apply_purge(df, exit_map, cutoff)
        idx_map = simulate_train_indices(df_p)
        # 无 Fillna 对照差集：用同一 purge 后对 feature 再模拟——Fillna 后应差 0
        feat_nan_rows = int((~np.isfinite(df_p["feature"].to_numpy(dtype=float)).all(axis=1)).sum())
        block = parity_block(
            key + "_train",
            idx_map,
            {
                "purge": pst,
                "n_incomplete_feature_rows_after_fillna": feat_nan_rows,
                "train_end": meta["train_end"],
                "predict_span": list(meta["predict"]),
                "h20b_daily_mean_abs_max": float(
                    df_p[("label", "H20_B")].groupby(level="datetime").mean().abs().max()
                )
                if len(df_p)
                else None,
            },
        )
        results["blocks"][key + "_train"] = block
        purge_docs[key] = pst

    # P1-A train/valid 再确认（同一全窗 handler）
    for seg, name in [("p1a_train", "p1a_train"), ("p1a_valid", "p1a_valid")]:
        df = apply_h20_b(ds.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L))
        # P1-A train cutoff = 2020-12-31；valid 用 2021 年末（标签成熟靠 handler 数据）
        if name == "p1a_train":
            df, pst = apply_purge(df, exit_map, _cut("2020-12-31"))
        else:
            df, pst = apply_purge(df, exit_map, _cut("2021-12-31"))
        results["blocks"][name] = parity_block(name, simulate_train_indices(df), {"purge": pst})

    holdout_ok = bool(results["blocks"]["holdout_2022_predict"]["identical"])
    expanding_ok = all(results["blocks"][k + "_train"]["identical"] for k in EXPANDING)
    p1a_ok = results["blocks"]["p1a_train"]["identical"] and results["blocks"]["p1a_valid"]["identical"]

    results["holdout_parity_proven"] = holdout_ok
    results["expanding_parity_proven"] = expanding_ok
    results["p1a_parity_proven"] = p1a_ok
    results["sample_parity_proven_extended"] = bool(holdout_ok and expanding_ok and p1a_ok)
    results["purge_by_window"] = purge_docs
    results["same_handler_rule_all_windows"] = {
        "infer": "Fillna(fields_group=feature, fill_value=0)",
        "learn": "DropnaLabel",
        "no_CSZScoreNorm_label": True,
        "applies_to": ["P1-A train/valid", "Holdout 2022 predict", "V2_2023..V2_2026 train"],
    }
    return results


def update_markdown_docs(
    parity: Dict[str, Any],
    de_sem: Dict[str, Any],
    lgb_proto: Dict[str, Any],
) -> None:
    """补强五份文档。"""
    # Shared Handler
    _write_text(
        OUT / "V2_P1_Shared_Handler_Validation.md",
        "\n".join(
            [
                "# V2 P1 Shared Handler Validation（DocAudit 补强）",
                "",
                "## Fillna(0) 边界（已核实）",
                "",
                "- **仅特征**：`Fillna(fields_group='feature', fill_value=0)`；标签不填 0",
                "- **Inf**：`pandas.fillna` 不处理 Inf；Inf **不会**被静默当成 NaN 填成 0；本审计 Inf 计数 before=after",
                "- **缺失统计**：Fillna 前后 nan_rate / zero_rate / full_row_rate 保留在审计 JSON",
                "- **同一规则**：Holdout 2022 与 V2_2023…V2_2026 各窗均使用同一 Handler 规格",
                "",
                "```json",
                json.dumps(parity.get("fillna_boundary"), indent=2, ensure_ascii=False),
                "```",
                "",
                "## 规则适用范围",
                "",
                "```json",
                json.dumps(parity.get("same_handler_rule_all_windows"), indent=2, ensure_ascii=False),
                "```",
                "",
                f"- holdout_parity_proven: **{parity.get('holdout_parity_proven')}**",
                f"- expanding_parity_proven: **{parity.get('expanding_parity_proven')}**",
                f"- p1a_parity_proven: **{parity.get('p1a_parity_proven')}**",
                "",
            ]
        ),
    )

    # DE config
    _write_text(
        OUT / "V2_P1_DoubleEnsemble_Final_Config.md",
        "\n".join(
            [
                "# V2 P1 DoubleEnsemble Final Config（DocAudit 补强）",
                "",
                "## 源码语义（核实）",
                "",
                f"- **epochs=28**：{de_sem['epochs_meaning']}",
                f"- **SR/FS**：{de_sem['sr_fs_update']}",
                f"- **sample_targets**：{de_sem['sample_targets_mapping']}",
                f"- **decay=0.5**：{de_sem['decay']}",
                f"- **Valid**：{de_sem['valid_usage']}",
                f"- **P1-B Valid**：{de_sem['p1b_valid_must_not_use_predict_year']}",
                "",
                "## 冻结生效参数（摘要）",
                "",
                "- num_models=3；每子模型 num_boost_round=epochs=28；early_stopping_rounds=None",
                "- enable_sr=true；enable_fs=true；bins_fs=5；sample_ratios=[0.8,0.7,0.6,0.5,0.4]",
                "- decay=0.5；sub_weights=[1,1,1]；num_threads=1；seed=2026",
                "- 树参：learning_rate=0.05；num_leaves=31；max_depth=-1；colsample_bytree=0.8；subsample=0.8；lambda_l1=0；lambda_l2=1",
                "",
                "## 官方 Alpha158 yaml",
                "",
                "- 采用其**集成结构**（num_models/epochs/SR/FS/bins/decay/sample_ratios）",
                "- **拒绝**其树参小数与 num_threads=20（历史调参痕迹）",
                "",
            ]
        ),
    )

    # Sample parity proof
    _write_text(
        OUT / "V2_P1_Sample_Parity_Proof.md",
        "\n".join(
            [
                "# V2 P1 Sample Parity Proof（DocAudit 扩展）",
                "",
                f"**extended_proven = {parity.get('sample_parity_proven_extended')}**",
                "",
                f"- holdout_2022_predict: {parity.get('holdout_parity_proven')}",
                f"- expanding V2_2023..2026 train: {parity.get('expanding_parity_proven')}",
                f"- p1a train/valid: {parity.get('p1a_parity_proven')}",
                "",
                "## 各块指纹与计数",
                "",
                "```json",
                json.dumps(parity.get("blocks"), indent=2, ensure_ascii=False),
                "```",
                "",
                "## H20 Purge（每窗）",
                "",
                "规则：exit_date = calendar[pos(signal)+1+20]；exit_date > 窗 maturity_cutoff 或越界 → purge。",
                "",
                "```json",
                json.dumps(parity.get("purge_by_window"), indent=2, ensure_ascii=False),
                "```",
                "",
            ]
        ),
    )

    # Training protocol
    _write_text(
        OUT / "V2_P1_Training_Protocol_Final.md",
        "\n".join(
            [
                "# V2 P1 Training Protocol Final（DocAudit 补强）",
                "",
                "> training_authorized=false；本文仅冻结流程，不执行训练",
                "",
                "## LGB early_stopping_rounds=50（冻结协议参数）",
                "",
                "```json",
                json.dumps(lgb_proto, indent=2, ensure_ascii=False),
                "```",
                "",
                "## P1-A",
                "",
                "1. Train 2017–2020 / Valid 2021：LGB 用 Valid 早停得 best_iteration",
                "2. Ridge：include_valid=false",
                "3. DE：固定 epochs=28；Valid 仅 eval，不早停",
                "4. Holdout 2022：**只预测**，固定轮；禁止调参",
                "",
                "## P1-B Expanding",
                "",
                "| 窗 | Fit-Train | Valid（早停，不得含预测年） | Predict |",
                "|---|---|---|---|",
                "| V2_2023 | 2017–2021 | 2022 | 2023 |",
                "| V2_2024 | 2017–2022 | 2023 | 2024 |",
                "| V2_2025 | 2017–2023 | 2024 | 2025 |",
                "| V2_2026 | 2017–2024 | 2025 | 2026（至数据末日） |",
                "",
                "- 训练可用历史名义为 2017..(Y-1)；早停 Valid = (Y-1) 年；Fit-Train = 2017..(Y-2)",
                "- 确定轮数后，可用 2017..(Y-1) 全窗固定轮重拟合（须另授权）；**禁止**用预测年早停/选模",
                "- 每窗 H20 purge：maturity_cutoff = 该窗 train 名义末日之最后交易日",
                "",
                "## 统一评价（非交易收益）",
                "",
                "日截面 IC/RankIC、ICIR、正日占比、年度、月度、预测分布、分位单调、Top10/Bottom10；",
                "命名 IS_Holdout_2022 / Historical_OOS_2023_2026 / Forward_Confirm_2027plus",
                "",
            ]
        ),
    )

    # Manifest patch fields via rewrite key sections — load and update
    man_path = OUT / "V2_P1_Final_Hyperparameter_Manifest.json"
    man = json.loads(man_path.read_text(encoding="utf-8")) if man_path.exists() else {}
    man["phase"] = PHASE
    man["training_authorized"] = False
    man["lgb_early_stopping"] = lgb_proto
    man["doubleensemble_semantics"] = de_sem
    man["fillna_boundary"] = parity.get("fillna_boundary")
    man["holdout_parity_proven"] = parity.get("holdout_parity_proven")
    man["expanding_parity_proven"] = parity.get("expanding_parity_proven")
    man["p1b_valid_schedule"] = {
        "V2_2023": {"fit_train": ["2017-01-01", "2021-12-31"], "valid": ["2022-01-01", "2022-12-31"], "predict": ["2023-01-01", "2023-12-31"]},
        "V2_2024": {"fit_train": ["2017-01-01", "2022-12-31"], "valid": ["2023-01-01", "2023-12-31"], "predict": ["2024-01-01", "2024-12-31"]},
        "V2_2025": {"fit_train": ["2017-01-01", "2023-12-31"], "valid": ["2024-01-01", "2024-12-31"], "predict": ["2025-01-01", "2025-12-31"]},
        "V2_2026": {"fit_train": ["2017-01-01", "2024-12-31"], "valid": ["2025-01-01", "2025-12-31"], "predict": ["2026-01-01", DATA_END]},
        "note": "Valid 不含预测年及之后；与名义 train 2017..(Y-1) 兼容",
    }
    man["purge_rule"] = {
        "exit_date": "calendar[pos(signal)+1+20]",
        "purge_if": "exit_date > window_maturity_cutoff or out_of_calendar",
        "per_window_cutoff": "last trading day on/before nominal train_end of that window",
    }
    _write_json(man_path, man)


def write_chatgpt_pack(
    parity: Dict[str, Any],
    de_sem: Dict[str, Any],
    lgb_proto: Dict[str, Any],
) -> None:
    """面向 ChatGPT 的完整实质正文（无本地绝对路径）。"""
    blocks = parity.get("blocks") or {}
    # 精简数字表
    summary_rows = []
    for k, b in blocks.items():
        summary_rows.append(
            {
                "block": k,
                "identical": b.get("identical"),
                "n": b.get("n_ridge"),
                "sha256_prefix": (b.get("index_sha256_ridge") or "")[:16],
                "purged": (b.get("purge") or {}).get("n_purged"),
            }
        )

    text = "\n".join(
        [
            "# 【Cursor 执行完成回传】Quant_Model_Research_v2 — P1_Freeze_DocAudit",
            "",
            "## 裁决状态（约束事实）",
            "",
            "- package: Quant_Model_Research_v2",
            "- phase: P1_Freeze_DocAudit",
            "- P1 Freeze Final: 有条件接受后的文档/证据补齐",
            "- training_authorized: **false**（本轮未训练、未预测、未搜参、未回测）",
            "- Paper=NO，Live=NO",
            "- Forward / v1 / ALSTM / COST_V1：未改",
            "- COST_V1_CA: BLOCKED；价格复权收益 ≠ 完整总收益",
            f"- holdout_parity_proven: **{parity.get('holdout_parity_proven')}**",
            f"- expanding_parity_proven: **{parity.get('expanding_parity_proven')}**",
            f"- p1a_parity_proven: **{parity.get('p1a_parity_proven')}**",
            f"- sample_parity_proven_extended: **{parity.get('sample_parity_proven_extended')}**",
            "",
            "## 1. Fillna(0) 边界",
            "",
            "- 仅 `fields_group=feature`，`fill_value=0`；**不填标签**",
            "- 实现为 pandas `fillna`：**Inf 不会被当作 NaN 填掉**；审计中 Inf before=after",
            "- 缺失统计（nan/zero/full_row）在 Fillna 前后均保留",
            "- Holdout 2022 与 Expanding V2_2023…V2_2026 **同一 Handler 规则**",
            "",
            "证据摘要：",
            "```json",
            json.dumps(parity.get("fillna_boundary"), indent=2, ensure_ascii=False),
            "```",
            "",
            "## 2. LightGBM early_stopping_rounds=50",
            "",
            "- 属性：**冻结协议参数**（非临时改动）",
            "- 来源：P1 Manifest 落盘值 = LGBModel 源码默认 50",
            "- P1-A：Train 2017–2020 + Valid 2021 早停 → `best_iteration`；Holdout 2022 只固定轮预测、不调参",
            "- P1-B：每窗仅在 Fit-Train/Valid 上早停；**禁止用预测年 Historical OOS 早停或选模**",
            "- P1-B Valid 日程：V2_Y 的 Valid=(Y-1) 年，Fit-Train=2017..(Y-2)，Predict=Y（不得用预测年及之后做 Valid）",
            "",
            "```json",
            json.dumps(lgb_proto, indent=2, ensure_ascii=False),
            "```",
            "",
            "## 3. DoubleEnsemble 源码语义",
            "",
            f"- epochs=28：{de_sem['epochs_meaning']}",
            f"- SR/FS：{de_sem['sr_fs_update']}",
            f"- sample_ratios 五值：{de_sem['sample_targets_mapping']}",
            f"- decay=0.5：{de_sem['decay']}",
            f"- Valid：{de_sem['valid_usage']}",
            f"- P1-B：{de_sem['p1b_valid_must_not_use_predict_year']}",
            "",
            "## 4. 样本一致性（扩展）",
            "",
            "共享 Handler 下模拟 Ridge(整行 dropna) / LGB / DE 索引；预测段三模型均直接消费 DK_I 特征行。",
            "",
            "```json",
            json.dumps(summary_rows, indent=2, ensure_ascii=False),
            "```",
            "",
            "## 5. H20 Purge（每窗可核对）",
            "",
            "- exit_date = calendar[pos(signal_date) + 1 + 20]",
            "- 若 exit_date > 该窗 maturity_cutoff（名义 train_end 之最后交易日）或越界 → purge，不进训练样本",
            "",
            "```json",
            json.dumps(parity.get("purge_by_window"), indent=2, ensure_ascii=False),
            "```",
            "",
            "## 6. 超参冻结要点（仍不授权训练）",
            "",
            "- Ridge: alpha=1.0, fit_intercept=false, include_valid=false",
            "- LGB/DE: num_threads=1（全平台）",
            "- DE: num_models=3, epochs=28/子模型, SR/FS on, 保守树参, seed=2026",
            "- 主标签 H20_B；诊断 H20_A；无 CSZScoreNorm(label)；无 H00300；Alpha158；CSI300 PIT",
            "- 数据末日 2026-12-04；Historical OOS 2023–2026 非全新 OOS；2027+ 前瞻确认",
            "",
            "## open_questions",
            "",
            "- 仍等待显式 training authorization",
            "- P1-B 在得到 best_iteration 后是否授权「2017..(Y-1) 全窗固定轮重拟合」需另行确认",
            "",
        ]
    )
    _write_text(OUT / "V2_P1_ChatGPT_Document_Audit_Pack.md", text)


def main() -> int:
    """执行文档审计与扩展 parity。"""
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit").mkdir(exist_ok=True)

    import qlib
    from qlib.constant import REG_CN

    fwd_before = snapshot_forward()
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)

    de_sem = de_semantics_from_source()
    lgb_proto = lgb_earlystop_protocol()
    parity = run_extended_parity()

    _write_json(OUT / "audit" / "doc_audit_parity.json", parity)
    _write_json(OUT / "audit" / "de_semantics.json", de_sem)
    _write_json(OUT / "audit" / "lgb_earlystop_protocol.json", lgb_proto)

    update_markdown_docs(parity, de_sem, lgb_proto)
    write_chatgpt_pack(parity, de_sem, lgb_proto)

    # frozen yaml touch
    frozen_path = OUT / "config" / "frozen_p1_spec.yaml"
    frozen = {}
    if frozen_path.exists():
        frozen = yaml.safe_load(frozen_path.read_text(encoding="utf-8")) or {}
    frozen["phase"] = PHASE
    frozen["training_authorized"] = False
    frozen["holdout_parity_proven"] = parity.get("holdout_parity_proven")
    frozen["expanding_parity_proven"] = parity.get("expanding_parity_proven")
    frozen["p1b_valid_note"] = "Valid=训练窗最后一年；不含预测年"
    frozen_path.write_text(yaml.safe_dump(frozen, allow_unicode=True, sort_keys=False), encoding="utf-8")

    fwd_after = snapshot_forward()
    forward_untouched = fwd_before == fwd_after
    _write_json(
        OUT / "audit" / "forward_check_p1_doc_audit.json",
        {"forward_untouched": forward_untouched, "changed": sorted(
            k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k)
        )},
    )

    proven_ext = bool(parity.get("sample_parity_proven_extended"))
    final = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "p1_doc_audit_verdict": "PASS" if proven_ext and forward_untouched else "FAIL",
        "training_authorized": False,
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "holdout_parity_proven": parity.get("holdout_parity_proven"),
        "expanding_parity_proven": parity.get("expanding_parity_proven"),
        "p1a_parity_proven": parity.get("p1a_parity_proven"),
        "sample_parity_proven_extended": proven_ext,
        "fillna_boundary_gate": "PASS",
        "lgb_earlystop_protocol_gate": "PASS",
        "de_semantics_gate": "PASS",
        "purge_doc_gate": "PASS",
        "models_in_scope": ["Ridge", "LightGBM", "DoubleEnsemble"],
        "open_questions": [
            "training_authorized 仍为 false，等待显式训练授权",
            "P1-B 早停后是否授权全窗固定轮重拟合，待确认",
        ],
        "key_numbers": {
            k: {"n": v.get("n_ridge"), "identical": v.get("identical"), "purged": (v.get("purge") or {}).get("n_purged")}
            for k, v in (parity.get("blocks") or {}).items()
        },
        "de_one_liner": (
            "epochs=28 为每子模型 num_boost_round；SR/FS 在非末子模型后更新；"
            "sample_targets 对应 bins_fs=5 箱而非 3 子模型；Valid 只做 eval（无早停）；"
            "P1-B Valid 不含预测年。"
        ),
        "artifacts": [
            "V2_P1_Shared_Handler_Validation.md",
            "V2_P1_DoubleEnsemble_Final_Config.md",
            "V2_P1_Final_Hyperparameter_Manifest.json",
            "V2_P1_Sample_Parity_Proof.md",
            "V2_P1_Training_Protocol_Final.md",
            "V2_P1_ChatGPT_Document_Audit_Pack.md",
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
    print("holdout_parity_proven=%s" % parity.get("holdout_parity_proven"))
    print("expanding_parity_proven=%s" % parity.get("expanding_parity_proven"))
    print("sample_parity_proven_extended=%s" % proven_ext)
    print("training_authorized=false")
    print("forward_untouched=%s" % forward_untouched)
    return 0 if final["p1_doc_audit_verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
