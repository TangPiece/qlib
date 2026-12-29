"""
Rolling21D_VolPrice_Final_Data_Reconciliation_v1 —— 最终数据对账（只读，不训练、不启动任何模型）。

1. 逐层行数对账（Train / Valid / OOS 标签成熟段 / OOS 尾部未成熟段 分开）：
   PIT 成员单元格 → 有行情行 → 严格 21 日窗口过滤 → Raw → Infer → DropnaLabel 前后 → CSRankNorm 前后
   → 模型可读取行 → 有效标签行；并逐一解释此前回传中的 280,384 / 280,736 / 287,036 / 352。
2. A/B 逐行一致性：instrument × signal_date × label × sample_validity，输出 intersection / A_only / B_only。
3. Batch 完整性：静态核验 Qlib 原生 LSTM / GRU / TCN 的 train_epoch / test_epoch / predict 循环，
   按默认 batch_size 计算各段被丢弃的样本数（不实例化、不运行模型）。
4. 配置一致性：直接比较落盘的两份 DatasetH 配置（除特征外逐项相同）。
结果写入 FINAL_DATA_RECONCILIATION.json。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/final_data_reconciliation_v1.py
"""

from __future__ import annotations

import inspect
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))

import revision_checks_v1 as rc  # noqa: E402  冻结的规则、表达式与切分

SEGS = ("train", "valid", "oos", "oos_tail")  # oos_tail = OOS 最后 21 个信号日（标签未成熟，不在 test 段内）
REPORTED = {"oos_strict_label_valid": 280384, "A_test_rows": 280736, "B_test_infer": 287036, "B_test_learn": 280384, "A_test_label_nan": 352}


def seg_ranges(bounds: dict, cal: pd.DatetimeIndex) -> dict:
    """各段的 [首信号日, 末信号日]；oos_tail 为 OOS 末信号日之后到日历末日。"""
    last_oos = pd.Timestamp(bounds["oos"]["last_signal"])
    tail_start = cal[cal > last_oos][0]
    return {
        "train": (pd.Timestamp(bounds["train"]["first_signal"]), pd.Timestamp(bounds["train"]["last_signal"])),
        "valid": (pd.Timestamp(bounds["valid"]["first_signal"]), pd.Timestamp(bounds["valid"]["last_signal"])),
        "oos": (pd.Timestamp(bounds["oos"]["first_signal"]), last_oos),
        "oos_tail": (tail_start, cal[-1]),
    }


def in_seg(idx: pd.MultiIndex, rng: tuple) -> np.ndarray:
    """行索引中信号日落在区间内的掩码（索引层名 datetime）。"""
    d = idx.get_level_values("datetime")
    return (d >= rng[0]) & (d <= rng[1])


def set_compare(a: pd.Index, b: pd.Index) -> dict:
    """逐行索引集合对比，输出交集 / 仅 A / 仅 B 行数。"""
    sa, sb = set(a), set(b)
    return {"intersection_count": len(sa & sb), "A_only_count": len(sa - sb), "B_only_count": len(sb - sa)}


def batch_audit(model_cls, rows: dict, batch_size: int) -> dict:
    """
    静态核验原生模型的批次循环：
    - train_epoch / test_epoch 中存在「剩余 < batch_size 即 break」→ 丢弃最后不满批次；
    - predict 中存在「剩余 < batch_size 时 end = sample_num」→ 不丢弃；
    并按各段行数计算丢弃数与「最后一批仅 1 个样本」风险（squeeze 后 0 维数组无法 concatenate）。
    """
    src_train = inspect.getsource(model_cls.train_epoch)
    src_test = inspect.getsource(model_cls.test_epoch)
    src_pred = inspect.getsource(model_cls.predict)
    src_fit = inspect.getsource(model_cls.fit)
    drop_pat = "if len(indices) - i < self.batch_size:\n                break"
    out = {
        "default_batch_size": batch_size,
        "train_epoch_drop_last": drop_pat in src_train,
        "train_epoch_shuffled": "np.random.shuffle(indices)" in src_train,
        "test_epoch_drop_last": drop_pat in src_test,
        "test_epoch_shuffled": "np.random.shuffle" in src_test,
        "predict_drop_last": "end = sample_num" not in src_pred,
        "fit_dropna_on_train_valid": "df_train.dropna()" in src_fit,
        "fit_uses_valid_test_epoch_for_early_stop": "test_epoch(x_valid, y_valid)" in src_fit,
        "segments": {},
    }
    for seg, n in rows.items():
        rem = n % batch_size
        out["segments"][seg] = {
            "rows": n,
            "dropped_per_epoch_train_or_early_stop_eval": rem,
            "predict_rows_covered": n,
            "predict_last_batch_size": rem if rem else batch_size,
            "predict_last_batch_size_eq_1_risk": rem == 1,
        }
    return out


def main() -> None:
    import qlib
    from qlib.config import REG_CN
    from qlib.contrib.model.pytorch_gru import GRU
    from qlib.contrib.model.pytorch_lstm import LSTM
    from qlib.contrib.model.pytorch_tcn import TCN
    from qlib.data import D
    from qlib.data.dataset.handler import DataHandlerLP
    from qlib.utils import init_instance_by_config

    qlib.init(provider_uri=rc.PROVIDER, region=REG_CN)
    cal = pd.DatetimeIndex(D.calendar(freq="day"))
    bounds = rc.segment_bounds(cal)
    rngs = seg_ranges(bounds, cal)
    res: dict = {
        "package": "Rolling21D_VolPrice_Final_Data_Reconciliation_v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "只读对账；不训练、不实例化或运行任何模型；无 IC/RankIC、无分层、无回测",
        "segment_ranges": {k: [str(a.date()), str(b.date())] for k, (a, b) in rngs.items()},
    }

    # ---------- 配置一致性：直接比较落盘配置 ----------
    cfg = {k: json.loads((OUT_DIR / f"experiment_{k}_dataset_config.json").read_text(encoding="utf-8")) for k in ("A", "B")}
    ha, hb = cfg["A"]["kwargs"]["handler"]["kwargs"], cfg["B"]["kwargs"]["handler"]["kwargs"]
    la, lb = ha["data_loader"]["kwargs"]["config"], hb["data_loader"]["kwargs"]["config"]
    res["config_consistency"] = {
        "same_universe_and_sample_filter": ha["instruments"] == hb["instruments"],
        "same_label_expr": la["label"] == lb["label"],
        "same_segments": cfg["A"]["kwargs"]["segments"] == cfg["B"]["kwargs"]["segments"],
        "same_handler_time_range": [ha["start_time"], ha["end_time"]] == [hb["start_time"], hb["end_time"]],
        "same_infer_processors": ha["infer_processors"] == hb["infer_processors"],
        "same_learn_processors_training_target": ha["learn_processors"] == hb["learn_processors"],
        "norm_fit_range_A": [ha["infer_processors"][0]["kwargs"]["fit_start_time"], ha["infer_processors"][0]["kwargs"]["fit_end_time"]],
        "norm_fit_range_B": [hb["infer_processors"][0]["kwargs"]["fit_start_time"], hb["infer_processors"][0]["kwargs"]["fit_end_time"]],
        "norm_fit_equals_train_segment": [ha["infer_processors"][0]["kwargs"]["fit_start_time"], ha["infer_processors"][0]["kwargs"]["fit_end_time"]]
        == cfg["A"]["kwargs"]["segments"]["train"],
        "feature_counts": [len(la["feature"][0]), len(lb["feature"][0])],
        "test_segment": cfg["A"]["kwargs"]["segments"]["test"],
        "handler_end_time": ha["end_time"],
    }

    # ---------- 第 0 / 1 层：PIT 成员单元格、有行情行（与特征无关，A/B 共用）----------
    spans = D.list_instruments(D.instruments(rc.MARKET), start_time=rngs["train"][0], end_time=cal[-1], as_list=False)
    cells = []
    for inst, sp in spans.items():
        for s, e in sp:
            d = cal[(cal >= pd.Timestamp(s)) & (cal <= pd.Timestamp(e))]
            cells.append(pd.MultiIndex.from_product([d, [inst]], names=["datetime", "instrument"]))
    pit_idx = cells[0].append(cells[1:]) if len(cells) > 1 else cells[0]
    rows_df = D.features(D.instruments(rc.MARKET), ["$close"], start_time=rngs["train"][0], end_time=cal[-1], freq="day")
    rows_idx = rows_df.swaplevel().sort_index().index.set_names(["datetime", "instrument"])

    # ---------- 构建 A / B handler（与落盘配置完全相同）----------
    handlers = {k: init_instance_by_config(cfg[k]["kwargs"]["handler"]) for k in ("A", "B")}
    data = {}
    for k, h in handlers.items():
        lab_r = h.fetch(col_set="label", data_key=DataHandlerLP.DK_R).iloc[:, 0]
        lab_i = h.fetch(col_set="label", data_key=DataHandlerLP.DK_I).iloc[:, 0]
        lab_l = h.fetch(col_set="label", data_key=DataHandlerLP.DK_L).iloc[:, 0]
        feat_i_nan = h.fetch(col_set="feature", data_key=DataHandlerLP.DK_I).isna().any(axis=1)
        data[k] = {"raw": lab_r, "infer": lab_i, "learn": lab_l, "feat_nan_row": feat_i_nan}

    # 标签分量：区分 T+1 开盘缺失与 T+21 收盘缺失
    comp = D.features(D.instruments(rc.MARKET), ["Ref($open, -1)", "Ref($close, -21)"], start_time=rngs["train"][0], end_time=cal[-1], freq="day")
    comp = comp.swaplevel().sort_index()
    comp.index = comp.index.set_names(["datetime", "instrument"])
    comp.columns = ["OPEN_T1", "CLOSE_T21"]

    # ---------- 逐层行数对账 ----------
    layers: dict = {}
    for seg in SEGS:
        r = rngs[seg]
        row = {
            "L0_pit_membership_cells": int(in_seg(pit_idx, r).sum()),
            "L1_rows_with_market_data": int(in_seg(rows_idx, r).sum()),
        }
        for k in ("A", "B"):
            dd = data[k]
            m_raw = in_seg(dd["raw"].index, r)
            m_inf = in_seg(dd["infer"].index, r)
            m_lrn = in_seg(dd["learn"].index, r)
            lab_seg = dd["infer"][m_inf]
            lrn_seg = dd["learn"][m_lrn]
            c = comp.reindex(lab_seg.index)
            # 模型可读取行：train/valid 走 fit（learn 数据），oos 走 predict（infer 数据）；oos_tail 不在 test 段
            if seg in ("train", "valid"):
                readable = int(m_lrn.sum())
            elif seg == "oos":
                readable = int(m_inf.sum())
            else:
                readable = 0
            row[k] = {
                "L2_strict_window_filtered": int(m_raw.sum()),
                "L3_raw_dataset": int(m_raw.sum()),
                "L4_infer_dataset": int(m_inf.sum()),
                "L4_infer_feature_rows_with_nan": int(dd["feat_nan_row"][m_inf].sum()),
                "L5_dropnalabel_before": int(m_inf.sum()),
                "L5_dropnalabel_after": int(m_lrn.sum()),
                "L6_csranknorm_before": int(m_lrn.sum()),
                "L6_csranknorm_after": int(m_lrn.sum()),
                "L6_csranknorm_label_nan_after": int(lrn_seg.isna().sum()),
                "L6_csranknorm_label_range": [float(lrn_seg.min()), float(lrn_seg.max())] if len(lrn_seg) else None,
                "L7_model_readable": readable,
                "L8_valid_label_rows": int(lab_seg.notna().sum()),
                "label_nan_rows": int(lab_seg.isna().sum()),
                "label_nan_open_t1_missing": int(c["OPEN_T1"].isna().sum()),
                "label_nan_close_t21_missing": int(c["CLOSE_T21"].isna().sum()),
                "label_nan_both_missing": int((c["OPEN_T1"].isna() & c["CLOSE_T21"].isna()).sum()),
            }
        row["n_signal_dates"] = int(pd.Index(data["A"]["raw"].index.get_level_values("datetime")[in_seg(data["A"]["raw"].index, r)]).nunique())
        layers[seg] = row
    res["row_reconciliation"] = layers

    # ---------- 解释此前回传的数字 ----------
    oos, tail = layers["oos"]["A"], layers["oos_tail"]["A"]
    res["reported_numbers_explained"] = {
        "reported": REPORTED,
        "oos_labeled_segment_infer_rows (=A test rows)": oos["L4_infer_dataset"],
        "oos_labeled_segment_learn_rows (=strict label-valid / B test learn)": oos["L5_dropnalabel_after"],
        "oos_labeled_segment_label_nan (=352)": oos["label_nan_rows"],
        "oos_tail_infer_rows": tail["L4_infer_dataset"],
        "oos_tail_label_nan_rows": tail["label_nan_rows"],
        "oos_tail_learn_rows": tail["L5_dropnalabel_after"],
        "infer_from_oos_start_to_calendar_end (=287,036)": oos["L4_infer_dataset"] + tail["L4_infer_dataset"],
        "learn_from_oos_start_to_calendar_end (=280,384)": oos["L5_dropnalabel_after"] + tail["L5_dropnalabel_after"],
        "identity_checks": {
            "280736_eq_oos_infer": oos["L4_infer_dataset"] == REPORTED["A_test_rows"],
            "280384_eq_oos_learn": oos["L5_dropnalabel_after"] == REPORTED["oos_strict_label_valid"],
            "287036_eq_oos_plus_tail_infer": oos["L4_infer_dataset"] + tail["L4_infer_dataset"] == REPORTED["B_test_infer"],
            "352_eq_oos_label_nan": oos["label_nan_rows"] == REPORTED["A_test_label_nan"],
            "6652_eq_tail_rows_plus_352": tail["L4_infer_dataset"] + oos["label_nan_rows"] == REPORTED["B_test_infer"] - REPORTED["B_test_learn"],
            "tail_all_labels_nan": tail["label_nan_rows"] == tail["L4_infer_dataset"],
        },
    }

    # ---------- A/B 逐行一致性 ----------
    ab: dict = {}
    for seg in SEGS:
        r = rngs[seg]
        a, b = data["A"], data["B"]
        ia = a["infer"][in_seg(a["infer"].index, r)]
        ib = b["infer"][in_seg(b["infer"].index, r)]
        va, vb = ia[ia.notna()], ib[ib.notna()]
        joined = pd.concat([ia.rename("A"), ib.rename("B")], axis=1, join="inner")
        ab[seg] = {
            "raw_index": set_compare(a["raw"][in_seg(a["raw"].index, r)].index, b["raw"][in_seg(b["raw"].index, r)].index),
            "valid_label_index": set_compare(va.index, vb.index),
            "learn_index": set_compare(a["learn"][in_seg(a["learn"].index, r)].index, b["learn"][in_seg(b["learn"].index, r)].index),
            "label_values_max_abs_diff": float(np.nanmax(np.abs(joined["A"] - joined["B"]))) if joined["A"].notna().any() else None,
            "sample_validity_identical": bool((joined["A"].notna() == joined["B"].notna()).all()),
        }
        if seg == "oos":
            # 最终评价样本 = test 段内有有效标签的行（predict 覆盖全部 infer 行，评价时剔除标签 NaN）
            ab[seg]["final_evaluation_index"] = set_compare(va.index, vb.index)
    res["ab_row_level"] = ab

    # ---------- Batch 完整性（静态核验 + 行数算术）----------
    seg_rows = {
        "train": layers["train"]["A"]["L5_dropnalabel_after"],
        "valid": layers["valid"]["A"]["L5_dropnalabel_after"],
        "oos_predict": layers["oos"]["A"]["L4_infer_dataset"],
    }
    res["batch_integrity"] = {name: batch_audit(cls, seg_rows, 2000) for name, cls in (("LSTM", LSTM), ("GRU", GRU), ("TCN", TCN))}
    # 验证段被早停评估丢弃的是排序后末尾的固定行（索引按 datetime, instrument 排序）
    vidx = data["A"]["learn"][in_seg(data["A"]["learn"].index, rngs["valid"])].index
    rem = len(vidx) % 2000
    res["batch_integrity"]["valid_early_stop_dropped_rows_deterministic"] = [[str(d.date()), i] for d, i in vidx[len(vidx) - rem :]] if rem else []

    path = OUT_DIR / "FINAL_DATA_RECONCILIATION.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    print("written:", path)


if __name__ == "__main__":
    main()
