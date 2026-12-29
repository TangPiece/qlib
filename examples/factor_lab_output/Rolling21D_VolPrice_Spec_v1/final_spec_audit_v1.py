"""
Rolling21D_VolPrice_Final_Spec_Audit_v1 —— 最终规格审查（只读，不训练）。

用 Qlib 原生组件按「未来 workflow 将使用的配置」构建实验 A / B 的 DataHandlerLP 与 MTSDatasetH，核验：
1. 实验 A 最终 11 个特征：NaN / Inf / 恒定值（全局、逐日截面）/ 完全重复（逐日截面 Spearman）/
   截面尺度问题（逐日与 Log($factor) 的 Spearman；已删除的复权成交量水平特征仅作参照）。
2. 实验 B 输入：126 列中的恒定列、完全重复列；删除恒定列后的实际维度与 MTSDatasetH(input_size=6) 的兼容性；
   MTSDatasetH 内部 nan_to_num 是否改变任何值；序列形状。
3. 标准化参数仅由 Train 拟合（RobustZScoreNorm 参数与手算 Train 中位数 / MAD 对账）；无 Fillna。
4. 训练目标（learn 标签 = CSRankNorm）与评价标签（infer 标签 = 原始复权收益）分离。
5. 时间切分边界复核。
不计算任何特征与收益的相关（无 IC / RankIC）、不分层、不回测、不训练。结果写入 FINAL_SPEC_AUDIT.json。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/final_spec_audit_v1.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))

import revision_checks_v1 as rc  # noqa: E402  复用冻结的规则、表达式与切分计算

PROVIDER = rc.PROVIDER
LABEL_EXPR = rc.LABEL_EXPR
INSTRUMENTS = {
    "market": rc.MARKET,
    "filter_pipe": [
        {
            "filter_type": "ExpressionDFilter",
            "rule_expression": rc.STRICT_RULE,
            "filter_start_time": None,
            "filter_end_time": None,
            "keep": False,
        }
    ],
}

# 实验 A 最终 11 个特征（按 ChatGPT Final Spec Audit 指令：删 AMT_SUM21、VOL_SUM21、VOL_MEAN21）
FINAL_A = [
    "AMT_MEAN21",
    "AMT_STD21",
    "AMT_MAX21",
    "AMT_RATIO_5_21",
    "VOL_RATIO_5_21",
    "AMT_TREND21",
    "VOL_TREND21",
    "RET21",
    "VOLATILITY21",
    "VWAP_DEV21",
    "AMT_RET_CORR21",
]
DROPPED_A_REFERENCE = ["AMT_SUM21", "VOL_SUM21", "VOL_MEAN21"]  # 仅作尺度问题参照，不进模型

DUP_THRESHOLD = 0.9999  # 逐日截面 Spearman 最小值高于此视为完全重复
HIGH_CORR = 0.9  # 逐日截面 Spearman 均值绝对值高于此列为高相关（诊断）
SCALE_FLAG = 0.3  # 与 Log($factor) 逐日 Spearman 均值绝对值高于此视为存在复权尺度问题


def handler_config(names: list[str], exprs: list[str], bounds: dict, end: str) -> dict:
    """与后续 Qlib workflow yaml 一致的 DataHandlerLP 配置（标准化只用 train 段拟合，无 Fillna）。"""
    return {
        "class": "DataHandlerLP",
        "module_path": "qlib.data.dataset.handler",
        "kwargs": {
            "instruments": INSTRUMENTS,
            "start_time": rc.IS_START,
            "end_time": end,
            "data_loader": {
                "class": "QlibDataLoader",
                "module_path": "qlib.data.dataset.loader",
                "kwargs": {"config": {"feature": (exprs, names), "label": ([LABEL_EXPR], ["LABEL0"])}},
            },
            "infer_processors": [
                {
                    "class": "RobustZScoreNorm",
                    "kwargs": {
                        "fields_group": "feature",
                        "clip_outlier": True,
                        "fit_start_time": bounds["train"]["first_signal"],
                        "fit_end_time": bounds["train"]["last_signal"],
                    },
                }
            ],
            "learn_processors": [
                {"class": "DropnaLabel"},
                {"class": "CSRankNorm", "kwargs": {"fields_group": "label"}},
            ],
        },
    }


def per_date_spearman(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """逐日截面 Spearman 矩阵，返回 (均值矩阵, 最小值矩阵)。"""
    ranks = df.groupby(level="datetime").rank()
    mats = []
    for _, g in ranks.groupby(level="datetime"):
        if len(g) >= 30:
            mats.append(g.corr().to_numpy())
    arr = np.stack(mats)
    cols = df.columns
    return pd.DataFrame(np.nanmean(arr, axis=0), cols, cols), pd.DataFrame(np.nanmin(arr, axis=0), cols, cols)


def quality_block(raw: pd.DataFrame) -> dict:
    """逐列 NaN / Inf / 全局恒定 / 逐日截面恒定比例。"""
    out = {}
    for c in raw.columns:
        v = raw[c].to_numpy(dtype=float)
        cs_std = raw[c].groupby(level="datetime").std()
        out[c] = {
            "nan": int(np.isnan(v).sum()),
            "inf": int(np.isinf(v).sum()),
            "global_constant": bool(np.nanstd(v) == 0),
            "n_unique_capped": int(min(pd.Series(v).nunique(), 1000)),
            "share_dates_cross_section_constant": float((cs_std.fillna(0) == 0).mean()),
        }
    return out


def main() -> None:
    import qlib
    from qlib.config import REG_CN
    from qlib.data import D
    from qlib.data.dataset.handler import DataHandlerLP
    from qlib.utils import init_instance_by_config

    qlib.init(provider_uri=PROVIDER, region=REG_CN)
    cal = pd.DatetimeIndex(D.calendar(freq="day"))
    end = str(cal[-1].date())
    bounds = rc.segment_bounds(cal)
    res: dict = {
        "package": "Rolling21D_VolPrice_Final_Spec_Audit_v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "只读最终规格审查；构建 handler/dataset 但不训练；无 IC/RankIC、无分层、无回测、无填补",
        "split_bounds": bounds,
    }

    # ---------- 实验 A ----------
    a_names = FINAL_A
    a_exprs = [rc.FEATURES_A[n] for n in a_names]
    h_a: DataHandlerLP = init_instance_by_config(handler_config(a_names, a_exprs, bounds, end))
    raw_a = h_a.fetch(col_set="feature", data_key=DataHandlerLP.DK_R)
    inf_a = h_a.fetch(col_set="feature", data_key=DataHandlerLP.DK_I)
    lab_raw = h_a.fetch(col_set="label", data_key=DataHandlerLP.DK_I).iloc[:, 0]
    lab_r = h_a.fetch(col_set="label", data_key=DataHandlerLP.DK_R).iloc[:, 0]
    lab_learn = h_a.fetch(col_set="label", data_key=DataHandlerLP.DK_L).iloc[:, 0]

    mean_sp, min_sp = per_date_spearman(raw_a)
    dup_pairs, high_pairs = [], []
    for x, y in combinations(a_names, 2):
        if min_sp.loc[x, y] >= DUP_THRESHOLD:
            dup_pairs.append([x, y, float(min_sp.loc[x, y])])
        if abs(mean_sp.loc[x, y]) >= HIGH_CORR:
            high_pairs.append([x, y, float(mean_sp.loc[x, y])])

    # 截面尺度问题：与 Log($factor) 的逐日 Spearman（已删除特征仅作参照）
    ref = D.features(
        INSTRUMENTS,
        ["Log($factor)"] + [rc.FEATURES_A[n] for n in DROPPED_A_REFERENCE],
        start_time=rc.IS_START,
        end_time=end,
        freq="day",
    )
    ref.columns = ["LOG_FACTOR"] + DROPPED_A_REFERENCE
    ref = ref.swaplevel().sort_index()
    ref.index = ref.index.set_names(["datetime", "instrument"])
    raw_a_sorted = raw_a.sort_index()
    joined = raw_a_sorted.join(ref, how="inner")
    sp_mean, _ = per_date_spearman(joined)
    scale = {c: float(sp_mean.loc[c, "LOG_FACTOR"]) for c in a_names + DROPPED_A_REFERENCE}

    # 标准化参数只由 train 拟合：与手算 train 中位数 / MAD 对账
    proc = h_a.infer_processors[0]
    dt = raw_a.index.get_level_values("datetime")
    tr = raw_a[(dt >= pd.Timestamp(bounds["train"]["first_signal"])) & (dt <= pd.Timestamp(bounds["train"]["last_signal"]))]
    med_tr = np.nanmedian(tr.to_numpy(dtype=float), axis=0)
    mad_tr = (np.nanmedian(np.abs(tr.to_numpy(dtype=float) - med_tr), axis=0) + 1e-12) * 1.4826
    med_all = np.nanmedian(raw_a.to_numpy(dtype=float), axis=0)

    res["experiment_A"] = {
        "final_features": {n: rc.FEATURES_A[n] for n in a_names},
        "n_features": len(a_names),
        "removed": {"AMT_SUM21": "与 AMT_MEAN21 完全重复", "VOL_SUM21": "复权成交量水平，存在截面尺度问题", "VOL_MEAN21": "同上"},
        "rows_raw": int(len(raw_a)),
        "quality": quality_block(raw_a),
        "exact_duplicate_pairs_min_daily_spearman_ge_0p9999": dup_pairs,
        "high_corr_pairs_mean_daily_spearman_abs_ge_0p9": high_pairs,
        "mean_daily_spearman_matrix": mean_sp.round(4).to_dict(),
        "scale_mean_daily_spearman_vs_log_factor": scale,
        "scale_flagged": [c for c, v in scale.items() if abs(v) >= SCALE_FLAG],
        "processed_infer_nan": int(inf_a.isna().to_numpy().sum()),
        "processed_infer_inf": int(np.isinf(inf_a.to_numpy(dtype=float)).sum()),
        "norm_fit_train_only": {
            "fit_start_time": str(proc.fit_start_time),
            "fit_end_time": str(proc.fit_end_time),
            "max_abs_diff_median_vs_manual_train": float(np.max(np.abs(proc.mean_train - med_tr))),
            "max_rel_diff_mad_vs_manual_train": float(np.max(np.abs(proc.std_train - mad_tr) / np.abs(mad_tr))),
            "max_rel_diff_median_train_vs_fullsample": float(
                np.max(np.abs(med_tr - med_all) / (np.abs(med_all) + 1e-12))
            ),
        },
        "labels": {
            # infer 段不处理标签：评价标签应与原始表达式值逐行相同
            "infer_label_equals_raw_label_expr": bool(
                lab_raw.index.equals(lab_r.index)
                and np.allclose(lab_raw.to_numpy(dtype=float), lab_r.to_numpy(dtype=float), equal_nan=True)
            ),
            "infer_label_raw_stats": {"p01": float(lab_raw.quantile(0.01)), "p50": float(lab_raw.median()), "p99": float(lab_raw.quantile(0.99))},
            "learn_label_rows": int(len(lab_learn)),
            "learn_label_nan": int(lab_learn.isna().sum()),
            "learn_label_min_max": [float(lab_learn.min()), float(lab_learn.max())],
            "learn_label_is_csrank": bool(lab_learn.abs().max() <= 0.5 * 3.46 + 1e-6),
        },
    }
    del h_a, raw_a, inf_a, joined, ref

    # ---------- 实验 B ----------
    b_names = list(rc.FEATURES_B)
    b_exprs = [rc.FEATURES_B[n] for n in b_names]
    h_b: DataHandlerLP = init_instance_by_config(handler_config(b_names, b_exprs, bounds, end))
    raw_b = h_b.fetch(col_set="feature", data_key=DataHandlerLP.DK_R)
    qb_ = quality_block(raw_b)
    constants = [c for c, v in qb_.items() if v["global_constant"]]
    # 完全重复列：数值逐元素相同
    hashes: dict = {}
    exact_dups = []
    for c in b_names:
        key = pd.util.hash_pandas_object(raw_b[c].round(7), index=False).sum()
        if key in hashes:
            exact_dups.append([hashes[key], c])
        else:
            hashes[key] = c
    # 高相关（全局 Spearman，10 万行随机子样本，排除恒定列）
    rng = np.random.default_rng(0)
    sub = raw_b.drop(columns=constants).iloc[rng.choice(len(raw_b), size=min(100000, len(raw_b)), replace=False)]
    spb = sub.rank().corr()
    near_dup_b = [
        [x, y, float(spb.loc[x, y])]
        for x, y in combinations(spb.columns, 2)
        if abs(spb.loc[x, y]) >= 0.999
    ]
    n_after = len(b_names) - len(constants)

    # MTSDatasetH 构建（只建数据集，不训练）：检查 nan_to_num 是否改变数值与序列形状
    from qlib.contrib.data.dataset import MTSDatasetH

    learn_feat = h_b.fetch(col_set="feature", data_key=DataHandlerLP.DK_L)
    nan_before = int(learn_feat.isna().to_numpy().sum())
    segments = {
        "train": (bounds["train"]["first_signal"], bounds["train"]["last_signal"]),
        "valid": (bounds["valid"]["first_signal"], bounds["valid"]["last_signal"]),
        "test": (bounds["oos"]["first_signal"], end),
    }
    ds = MTSDatasetH(handler=h_b, segments=segments, seq_len=rc.WIN, input_size=len(rc.B_FIELDS), horizon=rc.H, batch_size=-1, shuffle=False)
    train_ds = ds.prepare("train")
    train_ds.eval()
    first = next(iter(train_ds))
    seq = first["data"].cpu().numpy()
    # 序列还原对照：第 k 步第 j 字段 = 扁平列 (j*21 + k)，即 reshape(6, 21).T
    flat0 = ds._data[first["index"][0]]
    seq_recon_ok = bool(np.allclose(seq[0], flat0.reshape(len(rc.B_FIELDS), -1).T))
    inf_b = h_b.fetch(col_set="feature", data_key=DataHandlerLP.DK_I)

    res["experiment_B"] = {
        "n_columns_designed": len(b_names),
        "constant_columns": constants,
        "n_columns_after_dropping_constants": n_after,
        "after_drop_divisible_by_6": bool(n_after % 6 == 0),
        "after_drop_divisible_by_21": bool(n_after % 21 == 0),
        "mtsdataseth_input_size_requirement": "列数必须是 input_size 的整数倍（MTSDatasetH 内 assert），并按 reshape(input_size, -1).T 还原",
        "exact_duplicate_columns": exact_dups,
        "near_duplicate_pairs_global_spearman_ge_0p999": near_dup_b,
        "raw_nan_cells": int(raw_b.isna().to_numpy().sum()),
        "raw_inf_cells": int(np.isinf(raw_b.to_numpy(dtype=float)).sum()),
        "learn_feature_nan_before_mtsdataset": nan_before,
        "mtsdataset_nan_to_num_changed_cells": nan_before,
        "first_train_day_batch_shape": list(seq.shape),
        "sequence_reshape_consistent": seq_recon_ok,
        "constant_columns_unique_values_after_robust_zscore": {
            c: int(np.unique(inf_b[c].to_numpy()).size) for c in constants
        },
        "processed_infer_nan": int(inf_b.isna().to_numpy().sum()),
        "quality_examples": {k: qb_[k] for k in ("OPEN_L20", "CLOSE_L00", "VOLUME_L00", "AMOUNT_L00", "HIGH_L00", "LOW_L00")},
    }

    path = OUT_DIR / "FINAL_SPEC_AUDIT.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    brief = {
        "A_dup": dup_pairs,
        "A_high": high_pairs,
        "A_scale": scale,
        "A_norm": res["experiment_A"]["norm_fit_train_only"],
        "A_labels": res["experiment_A"]["labels"],
        "B": {k: v for k, v in res["experiment_B"].items() if k not in ("quality_examples",)},
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2, default=str))
    print("written:", path)


if __name__ == "__main__":
    main()
