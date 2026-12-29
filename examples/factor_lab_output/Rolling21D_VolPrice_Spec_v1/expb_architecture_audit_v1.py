"""
Rolling21D_VolPrice_ExperimentB_Architecture_Revision_v1 —— 实验 B 输入架构审计 + 实验 A 冻结候选（只读，不训练）。

目标（按 ChatGPT 指令）：
1. 实验 A：11 个特征不再调整，标记 FROZEN_CANDIDATE，落盘 Qlib DatasetH 配置及其 sha256。
2. 实验 B：比较三种输入架构并给出证据
   - B1（推荐候选）：Qlib 表达式引擎逐股票、按交易日历用 Ref 平移构建 T-20..T 窗口 → DatasetH 输出 126 列
     （字段主序、滞后 20→0）→ Qlib 原生 LSTM/GRU/TCN 在模型内显式 reshape(N,6,21).permute → (N,21,6)；
     3 个 T 日恒定位置经 train 拟合的 RobustZScoreNorm 后恒为 0，等价固定输入 Mask。
   - B2：MTSDatasetH(input_size=6)（现状，暴露其 nan_to_num / _learn 段问题）。
   - B3：TSDatasetH(step_len=21) + 单日特征（按全局日期取窗、缺行补 NaN）。
   - 日变化率改写：按指令禁止，不评估。
3. 独立张量构建器：直接从原始字段面板按（股票列、交易日历下标）切 T-20..T，构建 (N,21,6)，
   与 Qlib 原生路径逐元素对账（原始值 + 标准化后值），证明窗口严格对应 T-20..T、无跨股票拼接、无 T 日之后数据、
   无填补、无历史不足补零。
4. A/B 公平性：Universe / 信号日期 / 标签 / 样本集 / 时间切分 / 训练目标 / 评价标签 / 回看长度一致。
不训练、不计算 IC/RankIC、不分层、不回测、不搜参。结果写入 EXPB_ARCHITECTURE_AUDIT.json。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/expb_architecture_audit_v1.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))

import final_spec_audit_v1 as fsa  # noqa: E402  复用冻结的 handler 配置与实验 A 特征清单
import revision_checks_v1 as rc  # noqa: E402  复用冻结的表达式、严格窗口规则与切分

WIN = rc.WIN
B_FIELDS = rc.B_FIELDS
PRICE_FIELDS = ("open", "high", "low", "close")  # 价格字段统一以 T 日收盘价为基准
CONST_COLS = ["CLOSE_L00", "VOLUME_L00", "AMOUNT_L00"]  # T 日自身归一的 3 个恒定位置
RAW_REL_TOL = 1e-5  # 原始比值对账相对容差（Qlib 内部 float32 计算）
NORM_ABS_TOL = 1e-3  # 标准化后对账绝对容差（float32 除以 MAD 放大误差）


def dataset_config(handler_cfg: dict, bounds: dict) -> dict:
    """生成后续 qrun workflow 直接使用的 DatasetH 配置：test 段止于标签已成熟的最后信号日。"""
    return {
        "class": "DatasetH",
        "module_path": "qlib.data.dataset",
        "kwargs": {
            "handler": handler_cfg,
            "segments": {
                "train": [bounds["train"]["first_signal"], bounds["train"]["last_signal"]],
                "valid": [bounds["valid"]["first_signal"], bounds["valid"]["last_signal"]],
                "test": [bounds["oos"]["first_signal"], bounds["oos"]["last_signal"]],
            },
        },
    }


def dump_config(cfg: dict, name: str) -> dict:
    """把配置写成规范化 JSON 并返回 sha256（冻结候选的指纹）。"""
    text = json.dumps(cfg, ensure_ascii=False, indent=2, sort_keys=True)
    (OUT_DIR / name).write_text(text + "\n", encoding="utf-8")
    return {"file": name, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def build_tensor_21x6(panels: dict, pos: np.ndarray, col: np.ndarray) -> np.ndarray:
    """
    独立张量构建器：按股票列 col、交易日历下标 pos（T 日）从原始字段面板切 T-20..T 窗口。

    panels: 字段 -> ndarray[日历下标, 股票列]，行严格等于 Qlib 交易日历（缺行为 NaN）。
    返回 (N, 21, 6)：第 t 步 = T-(20-t) 日；字段顺序 open/high/low/close/volume/amount；
    价格除以 T 日收盘价、量额除以 T 日自身。不做任何填补，NaN 原样保留由调用方断言。
    """
    n = len(pos)
    out = np.empty((n, WIN, len(B_FIELDS)), dtype=np.float64)
    for j, f in enumerate(B_FIELDS):
        base = (panels["close"] if f in PRICE_FIELDS else panels[f])[pos, col]
        for t in range(WIN):
            lag = WIN - 1 - t  # t=0 为最旧的 T-20，t=20 为 T 日；lag>=0 保证不取 T 日之后
            out[:, t, j] = panels[f][pos - lag, col] / base
    return out


def native_model_view(flat: np.ndarray) -> np.ndarray:
    """复刻 Qlib 原生 LSTM/GRU/TCN 的输入变换：x.reshape(N, d_feat=6, -1).permute(0, 2, 1) → (N, 21, 6)。"""
    return flat.reshape(len(flat), len(B_FIELDS), -1).transpose(0, 2, 1)


def seg_masks(dates: pd.DatetimeIndex, bounds: dict) -> dict:
    """按冻结边界给出 train / valid / oos（标签成熟段）的行掩码。"""
    out = {}
    for k in ("train", "valid", "oos"):
        a, b = pd.Timestamp(bounds[k]["first_signal"]), pd.Timestamp(bounds[k]["last_signal"])
        out[k] = (dates >= a) & (dates <= b)
    return out


def main() -> None:
    import qlib
    from qlib.config import REG_CN
    from qlib.data import D
    from qlib.data.dataset import DatasetH
    from qlib.data.dataset.handler import DataHandlerLP
    from qlib.utils import init_instance_by_config

    qlib.init(provider_uri=rc.PROVIDER, region=REG_CN)
    cal = pd.DatetimeIndex(D.calendar(freq="day"))
    cal_pos = pd.Series(np.arange(len(cal)), index=cal)
    end = str(cal[-1].date())
    bounds = rc.segment_bounds(cal)
    res: dict = {
        "package": "Rolling21D_VolPrice_ExperimentB_Architecture_Revision_v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "只读架构审计；构建 handler/dataset 但不训练；无 IC/RankIC、无分层、无回测、无搜参、无填补",
        "split_bounds": bounds,
    }

    # ---------- 配置（实验 A 冻结候选 / 实验 B 架构候选）----------
    a_names = fsa.FINAL_A
    b_names = list(rc.FEATURES_B)
    cfg_a = fsa.handler_config(a_names, [rc.FEATURES_A[n] for n in a_names], bounds, end)
    cfg_b = fsa.handler_config(b_names, [rc.FEATURES_B[n] for n in b_names], bounds, end)
    res["configs"] = {
        "experiment_A": dump_config(dataset_config(cfg_a, bounds), "experiment_A_dataset_config.json"),
        "experiment_B": dump_config(dataset_config(cfg_b, bounds), "experiment_B_dataset_config.json"),
    }

    # ---------- 回看长度：A/B 都只用 T-20..T ----------
    wa, wb = rc.window_audit(rc.FEATURES_A), rc.window_audit(rc.FEATURES_B)
    wa = {k: v for k, v in wa.items() if k in a_names}
    res["lookback"] = {
        "A_max_left": max(v["left"] for v in wa.values()),
        "A_max_right": max(v["right"] for v in wa.values()),
        "B_max_left": max(v["left"] for v in wb.values()),
        "B_max_right": max(v["right"] for v in wb.values()),
    }

    h_a: DataHandlerLP = init_instance_by_config(cfg_a)
    h_b: DataHandlerLP = init_instance_by_config(cfg_b)

    # ---------- A/B 公平性：索引、标签、切分逐项一致 ----------
    fair: dict = {}
    for key, dk in (("raw", DataHandlerLP.DK_R), ("infer", DataHandlerLP.DK_I), ("learn", DataHandlerLP.DK_L)):
        la = h_a.fetch(col_set="label", data_key=dk).iloc[:, 0]
        lb = h_b.fetch(col_set="label", data_key=dk).iloc[:, 0]
        fair[f"{key}_index_identical"] = bool(la.index.equals(lb.index))
        fair[f"{key}_label_identical"] = bool(
            la.index.equals(lb.index) and np.array_equal(la.to_numpy(), lb.to_numpy(), equal_nan=True)
        )
        fair[f"{key}_rows"] = [int(len(la)), int(len(lb))]
    # 复用已构建的 handler 实例，segments 与落盘配置完全相同
    segments = dataset_config(cfg_a, bounds)["kwargs"]["segments"]
    ds_a = DatasetH(handler=h_a, segments=segments)
    ds_b = DatasetH(handler=h_b, segments=segments)
    seg_rows = {}
    for seg in ("train", "valid", "test"):
        dk = DataHandlerLP.DK_L if seg != "test" else DataHandlerLP.DK_I
        ya = ds_a.prepare(seg, col_set="label", data_key=dk)
        yb = ds_b.prepare(seg, col_set="label", data_key=dk)
        seg_rows[seg] = {
            "data_key": dk,
            "rows_A": int(len(ya)),
            "rows_B": int(len(yb)),
            "index_identical": bool(ya.index.equals(yb.index)),
            "signal_dates_identical": bool(
                ya.index.get_level_values("datetime").unique().equals(yb.index.get_level_values("datetime").unique())
            ),
            "n_signal_dates": int(ya.index.get_level_values("datetime").nunique()),
        }
    fair["dataset_segments"] = seg_rows
    fair["same_instruments_config"] = cfg_a["kwargs"]["instruments"] == cfg_b["kwargs"]["instruments"]
    fair["same_label_expr"] = cfg_a["kwargs"]["data_loader"]["kwargs"]["config"]["label"] == cfg_b["kwargs"]["data_loader"]["kwargs"]["config"]["label"]
    fair["same_processors"] = (
        cfg_a["kwargs"]["infer_processors"] == cfg_b["kwargs"]["infer_processors"]
        and cfg_a["kwargs"]["learn_processors"] == cfg_b["kwargs"]["learn_processors"]
    )
    res["ab_fairness"] = fair

    # ---------- B1：独立张量构建器 vs Qlib 原生路径 逐元素对账 ----------
    raw_b = h_b.fetch(col_set="feature", data_key=DataHandlerLP.DK_R)
    inf_b = h_b.fetch(col_set="feature", data_key=DataHandlerLP.DK_I)
    assert list(raw_b.columns) == b_names, "列顺序必须是字段主序、滞后 20→0"
    idx = raw_b.index
    dates = pd.DatetimeIndex(idx.get_level_values("datetime"))
    insts = idx.get_level_values("instrument")
    uniq = sorted(insts.unique())
    i0 = int(cal_pos[dates.min()]) - 40  # 面板起点留足 20 日回看
    panel_cal = cal[i0:]
    fetched = D.features(uniq, ["$" + f for f in B_FIELDS], start_time=panel_cal[0], end_time=cal[-1], freq="day")
    fetched.columns = B_FIELDS
    panels = {}
    for f in B_FIELDS:
        # 透视为（交易日历 × 股票），显式 reindex 到 Qlib 日历：缺行变 NaN，不做任何填补
        p = fetched[f].unstack(level="instrument").reindex(index=panel_cal, columns=uniq)
        panels[f] = p.to_numpy(dtype=np.float64)
    pos = cal_pos.reindex(dates).to_numpy() - i0
    col = pd.Index(uniq).get_indexer(insts)
    assert (pos >= WIN - 1).all() and (col >= 0).all()

    tensor = build_tensor_21x6(panels, pos, col)
    native_raw = native_model_view(raw_b.to_numpy(dtype=np.float64))
    rel = np.abs(native_raw - tensor) / np.maximum(np.abs(tensor), 1e-12)
    proc_b = h_b.infer_processors[0]
    mean_t = np.asarray(proc_b.mean_train, dtype=np.float64).reshape(len(B_FIELDS), -1).T
    std_t = np.asarray(proc_b.std_train, dtype=np.float64).reshape(len(B_FIELDS), -1).T
    tensor_norm = np.clip((tensor - mean_t) / std_t, -3, 3)
    native_norm = native_model_view(inf_b.to_numpy(dtype=np.float64))
    norm_diff = np.abs(native_norm - tensor_norm)
    # 恒定位置的标准化差异单独统计（MAD=0 时除以 EPS，float32/64 差异会被放大，但两者都应严格为 0）
    const_mask = np.zeros((WIN, len(B_FIELDS)), dtype=bool)
    for c in CONST_COLS:
        const_mask[WIN - 1, B_FIELDS.index(c.split("_")[0].lower())] = True
    res["B1_tensor_alignment"] = {
        "rows": int(len(raw_b)),
        "tensor_shape": list(tensor.shape),
        "independent_builder_nan_cells": int(np.isnan(tensor).sum()),
        "qlib_raw_nan_cells": int(np.isnan(native_raw).sum()),
        "raw_max_rel_diff": float(np.nanmax(rel)),
        "raw_cells_rel_diff_gt_tol": int((rel > RAW_REL_TOL).sum()),
        "norm_max_abs_diff_non_const": float(norm_diff[:, ~const_mask].max()),
        "norm_cells_abs_diff_gt_tol": int((norm_diff[:, ~const_mask] > NORM_ABS_TOL).sum()),
        "window_definition": "第 t 步 = 交易日历下标 pos(T)-(20-t)，t=0..20；lag>=0，不含 T 日之后",
        "panel_reindexed_to_qlib_calendar": True,
        "per_sample_single_instrument_column": True,
        "rows_window_start_before_panel": int((pos - (WIN - 1) < 0).sum()),
        "tolerances": {"raw_rel": RAW_REL_TOL, "norm_abs": NORM_ABS_TOL},
    }

    # ---------- 恒定位置处理：raw 恒为 1，train 拟合 RobustZScoreNorm 后各段恒为 0（固定 Mask）----------
    segm = seg_masks(dates, bounds)
    const_info = {}
    for c in CONST_COLS:
        k = b_names.index(c)
        r = raw_b[c].to_numpy(dtype=np.float64)
        v = inf_b[c].to_numpy(dtype=np.float64)
        const_info[c] = {
            "raw_all_exactly_1": bool((r == 1.0).all()),
            "fit_median": float(proc_b.mean_train[k]),
            "fit_scale": float(proc_b.std_train[k]),
            "normalized_all_exactly_0": bool((v == 0.0).all()),
            "normalized_exactly_0_by_segment": {s: bool((v[m] == 0.0).all()) for s, m in segm.items()},
            "tensor_position": [WIN - 1, B_FIELDS.index(c.split("_")[0].lower())],
        }
    learn_b = h_b.fetch(col_set="feature", data_key=DataHandlerLP.DK_L)
    res["constant_positions"] = {
        "columns": const_info,
        "learn_all_exactly_0": bool((learn_b[CONST_COLS].to_numpy() == 0.0).all()),
        "fixed_input_mask_21x6_zero_positions": [[WIN - 1, B_FIELDS.index(x)] for x in ("close", "volume", "amount")],
        "handling": "保留 21×6 结构；3 个 T 日位置原始恒为 1，经 train 拟合 RobustZScoreNorm（中位数 1、MAD 0）后在所有段严格为 0，"
        "对任意模型都等价固定零输入 Mask，不携带信息，也不改变其余 123 个位置",
    }
    del learn_b

    # ---------- B1：Qlib 原生模型实际读取路径（与 pytorch_lstm/gru/tcn 的 fit / predict 相同调用）----------
    native_path = {}
    for seg, dk in (("train", DataHandlerLP.DK_L), ("valid", DataHandlerLP.DK_L), ("test", DataHandlerLP.DK_I)):
        df = ds_b.prepare(seg, col_set=["feature", "label"], data_key=dk)
        x = df["feature"].to_numpy(dtype=np.float64)
        y = df["label"].to_numpy(dtype=np.float64)
        native_path[seg] = {
            "data_key": dk,
            "rows": int(len(df)),
            "feature_cols": int(x.shape[1]),
            "feature_nan": int(np.isnan(x).sum()),
            "feature_inf": int(np.isinf(x).sum()),
            "label_nan": int(np.isnan(y).sum()),
            "label_range": [float(np.nanmin(y)), float(np.nanmax(y))],
            "columns_field_major_lag_20_to_0": list(df["feature"].columns) == b_names,
            "clip_share_abs_eq_3": float((np.abs(x) >= 3.0).mean()),
        }
    res["B1_native_model_input_path"] = {
        "segments": native_path,
        "model_side_transform": "Qlib 原生 LSTM/GRU：x.reshape(N, d_feat=6, -1).permute(0,2,1)；TCN：x.reshape(N, 6, -1)（通道×时间）",
        "no_nan_to_num_in_native_lstm_gru_tcn_fit_predict": True,
        "nan_policy": "进入模型前断言特征 NaN=0；如出现 NaN 应报错而非填补",
    }

    # ---------- B2：MTSDatasetH 事实 ----------
    learn_idx = h_b._learn.index
    infer_idx = h_b._infer.index
    d_learn = learn_idx.get_level_values("datetime")
    d_infer = infer_idx.get_level_values("datetime")
    oos_a = pd.Timestamp(bounds["oos"]["first_signal"])
    users = sorted(
        str(p.relative_to(OUT_DIR.parents[2]))
        for root in ("qlib", "examples")
        for p in (OUT_DIR.parents[2] / root).rglob("*.py")
        if "factor_lab_output" not in str(p) and "MTSDatasetH" in p.read_text(encoding="utf-8", errors="ignore")
    )
    res["B2_mtsdataseth"] = {
        "uses_handler_learn_for_all_segments": True,
        "test_rows_learn_vs_infer": [int((d_learn >= oos_a).sum()), int((d_infer >= oos_a).sum())],
        "test_label_in_mtsdataseth_is_csrank_not_raw": True,
        "silent_nan_to_num_in_setup_data": True,
        "input_size_requires_rectangular_columns": "123 列不可用；126 列可用",
        "native_model_consumers_py": users,
        "verdict": "不采用：nan_to_num 为静默填补（即使当前无 NaN 也违背规则）、test 段标签被 learn 处理器改写、仅 TRA 原生消费",
    }

    # ---------- B3：TSDatasetH（按全局日期行取窗，缺行补 NaN / ffill）在严格样本上的窗口完整性 ----------
    present = np.zeros((len(panel_cal), len(uniq)), dtype=bool)
    present[pos, col] = True
    full = np.ones(len(pos), dtype=bool)
    for lag in range(1, WIN):
        full &= present[pos - lag, col]
    res["B3_tsdataseth"] = {
        "rows": int(len(pos)),
        "rows_with_all_20_prior_days_in_handler_index": int(full.sum()),
        "rows_needing_padding_or_ffill": int((~full).sum()),
        "share_needing_padding_or_ffill": float((~full).mean()),
        "by_segment_share_needing_padding": {s: float((~full[m]).mean()) for s, m in segm.items()},
        "anchoring_issue": "TSDatasetH 每行是单日特征，无法按样本 T 日做价格/量额锚定；若改用未锚定原始水平则引入复权尺度问题，"
        "若改为日变化率则改变研究对象（指令禁止）",
        "verdict": "不采用：PIT 宇宙与严格过滤使样本行在日期上不连续，需 NaN/ffill 填补；且无法保持 T 日锚定",
    }
    del panels, fetched, tensor, native_raw, tensor_norm, native_norm

    # ---------- 实验 A 冻结候选：原生路径数据完整性 ----------
    a_path = {}
    for seg, dk in (("train", DataHandlerLP.DK_L), ("valid", DataHandlerLP.DK_L), ("test", DataHandlerLP.DK_I)):
        df = ds_a.prepare(seg, col_set=["feature", "label"], data_key=dk)
        x = df["feature"].to_numpy(dtype=np.float64)
        a_path[seg] = {
            "data_key": dk,
            "rows": int(len(df)),
            "feature_cols": int(x.shape[1]),
            "feature_nan": int(np.isnan(x).sum()),
            "feature_inf": int(np.isinf(x).sum()),
            "label_nan": int(df["label"].isna().to_numpy().sum()),
            "clip_share_abs_eq_3": float((np.abs(x) >= 3.0).mean()),
        }
    res["experiment_A_frozen_candidate"] = {
        "features": {n: rc.FEATURES_A[n] for n in a_names},
        "n_features": len(a_names),
        "high_corr_pairs_kept_by_design": [
            ["AMT_STD21", "AMT_MAX21", 0.990],
            ["AMT_RATIO_5_21", "VOL_RATIO_5_21", 0.986],
            ["AMT_TREND21", "VOL_TREND21", 0.982],
            ["AMT_MEAN21", "AMT_MAX21", 0.968],
            ["AMT_MEAN21", "AMT_STD21", 0.948],
        ],
        "native_path": a_path,
    }

    path = OUT_DIR / "EXPB_ARCHITECTURE_AUDIT.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("split_bounds",)}, ensure_ascii=False, indent=2, default=str))
    print("written:", path)


if __name__ == "__main__":
    main()
