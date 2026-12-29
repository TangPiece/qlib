#!/usr/bin/env python3
"""LightGBM_Model_Research_v1 —— P1 执行（P1-A 早停冻结 → Gate PASS → P1-B Expanding）。

职责：
  - 按冻结规格用 Alpha158 + Y_H21（个股复权 Open − H00300 Close）训练 LGBModel
  - P1-A：Train 2017–2020 + Valid 2021 一次早停 → 冻结 best_iteration；Holdout 2022 直接预测
  - P1-B：固定 best_iteration、不再早停，按年 Expanding 重训并预测 2023–2026
  - 落盘报告 / gate / 模型；不搜参、不回测、不改 Forward、不改 ALSTM、不实现 COST_V1_CA
Paper=NO，Live=NO；不调用 AI Relay。
"""

from __future__ import annotations

import hashlib
import json
import pickle
import re
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib  # noqa: E402
from qlib.constant import REG_CN  # noqa: E402
from qlib.contrib.data.handler import Alpha158  # noqa: E402
from qlib.contrib.model.gbdt import LGBModel  # noqa: E402
from qlib.data import D  # noqa: E402
from qlib.data.dataset import DatasetH  # noqa: E402
from qlib.data.dataset.handler import DataHandlerLP  # noqa: E402
from qlib.workflow import R  # noqa: E402

import qlib_bridge as qb  # noqa: E402

PACKAGE = "LightGBM_Model_Research_v1"
PHASE = "P1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
ALSTM_PRED = (
    _QLIB_EXAMPLES
    / "factor_lab_output"
    / "Qlib_Model_Trading_Qualification_v1"
    / "pred_frozen.parquet"
)

MARKET = "csi300"
BENCH_TR = "H00300"
BENCH_PRICE = "SH000300"
PRIMARY_H = 21
SEED = 2026

# 冻结窗口（与 Updated_Frozen_Config / training_protocol 一致）
IS_START = "2017-01-03"
OOS_END = "2026-12-02"
HANDLER_START = "2016-01-04"  # Alpha158 滚动窗预热
HANDLER_END = "2026-12-04"

# 冻结超参（threads 环境适配：effective=1）
FROZEN_HP: Dict[str, Any] = {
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
    "early_stopping_rounds": 100,
    "seed": 2026,
    "num_threads": -1,  # 请求值；darwin 上 LGBModel 强制 effective=1
}

# Y_H21：个股复权 Open 腿 − H00300 Close 腿（价格类型不对称，已冻结）
LABEL_EXPR_H21 = (
    "Ref($open, -22)/Ref($open, -1) - 1 - "
    "ChangeInstrument('H00300', Ref($close, -22)/Ref($close, -1) - 1)"
)
LABEL_EXPR_H10 = (
    "Ref($open, -11)/Ref($open, -1) - 1 - "
    "ChangeInstrument('H00300', Ref($close, -11)/Ref($close, -1) - 1)"
)
LABEL_EXPR_H42 = (
    "Ref($open, -43)/Ref($open, -1) - 1 - "
    "ChangeInstrument('H00300', Ref($close, -43)/Ref($close, -1) - 1)"
)

# 旧诊断极值（SH000300 Open 口径）——审计必须覆盖
OLD_EXTREME_MAX = {"datetime": "2020-07-10", "instrument": "SH601216", "value": 2.388127326965332}
OLD_EXTREME_MIN = {"datetime": "2017-12-28", "instrument": "SH600074", "value": -0.7261787056922913}


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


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


def _sha256(path: Path) -> str:
    """文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ds(x: Any) -> Optional[str]:
    """日期 → YYYY-MM-DD。"""
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return str(pd.Timestamp(x).date())


def snapshot_forward() -> Dict[str, str]:
    """EP Forward 指纹（只读）。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def label_definition_hash() -> str:
    """标签定义指纹（表达式 + 基准 + 对齐状态）。"""
    payload = {
        "primary": "Y_H21",
        "expr": LABEL_EXPR_H21,
        "benchmark": BENCH_TR,
        "stock_price_type": "adjusted_open",
        "benchmark_price_type": "close",
        "alignment_status": "ASYMMETRIC",
        "H": PRIMARY_H,
        "entry": "T+1",
        "exit": "T+22",
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def hyperparam_fingerprint(extra: Optional[Dict[str, Any]] = None) -> str:
    """超参指纹（含有效线程）。"""
    obj = dict(FROZEN_HP)
    obj["effective_num_threads"] = 1
    obj["predict_num_threads"] = 1
    if extra:
        obj.update(extra)
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _dist(arr: np.ndarray) -> Dict[str, Any]:
    """有限值分布摘要。"""
    a = np.asarray(arr, dtype=float)
    a = a[np.isfinite(a)]
    if a.size == 0:
        return {"n": 0, "mean": None, "std": None, "min": None, "max": None, "p1": None, "p50": None, "p99": None}
    return {
        "n": int(a.size),
        "mean": float(a.mean()),
        "std": float(a.std(ddof=1)) if a.size > 1 else 0.0,
        "min": float(a.min()),
        "max": float(a.max()),
        "p1": float(np.percentile(a, 1)),
        "p50": float(np.percentile(a, 50)),
        "p99": float(np.percentile(a, 99)),
    }


def daily_ic(pred: pd.Series, label: pd.Series) -> Tuple[float, float, int]:
    """按日截面 Pearson IC / Spearman RankIC 的均值；返回 (ic, rank_ic, n_days)。"""
    df = pd.concat([pred.rename("p"), label.rename("y")], axis=1).dropna()
    if df.empty:
        return float("nan"), float("nan"), 0
    # MultiIndex (datetime, instrument)
    if not isinstance(df.index, pd.MultiIndex):
        return float("nan"), float("nan"), 0
    # 统一用 datetime 层
    lvl = 0 if df.index.names[0] in ("datetime", "date", None) else 1
    ics, rics = [], []
    for _, g in df.groupby(level=lvl):
        if len(g) < 5:
            continue
        ics.append(g["p"].corr(g["y"], method="pearson"))
        rics.append(g["p"].corr(g["y"], method="spearman"))
    ics_a = np.array([x for x in ics if np.isfinite(x)], dtype=float)
    rics_a = np.array([x for x in rics if np.isfinite(x)], dtype=float)
    return (
        float(ics_a.mean()) if ics_a.size else float("nan"),
        float(rics_a.mean()) if rics_a.size else float("nan"),
        int(max(ics_a.size, rics_a.size)),
    )


def last_kept_signal(cal: pd.DatetimeIndex, cutoff: str, h: int = PRIMARY_H) -> pd.Timestamp:
    """成熟标签 purge：退出日=cal[pos(t)+1+h] ≤ cutoff 的末个信号日。"""
    cut = pd.Timestamp(cutoff)
    pos = {d: i for i, d in enumerate(cal)}
    kept = None
    for d in cal:
        if d > cut:
            break
        j = pos[d] + 1 + h
        if j < len(cal) and cal[j] <= cut:
            kept = d
    if kept is None:
        raise RuntimeError("无法计算 last_kept_signal：cutoff=%s H=%d" % (cutoff, h))
    return kept


def first_last_td(cal: pd.DatetimeIndex, year: int) -> Tuple[str, str]:
    """自然年首末交易日。"""
    ys = cal[cal.year == year]
    return _ds(ys[0]), _ds(ys[-1])


# ---------------------------------------------------------------------------
# 配置更新（alignment 字段）
# ---------------------------------------------------------------------------


def update_frozen_config() -> Dict[str, Any]:
    """写入 alignment_status 等冻结字段到 config/frozen_config.yaml 与 updated_frozen_config.yaml。"""
    cfg_path = OUT / "config" / "frozen_config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    label = dict(cfg.get("label") or {})
    label.update(
        {
            "primary": "Y_H21",
            "definition_formal": "Stock_adjOpen[t+22]/Open[t+1]-1 − H00300_Close[t+22]/Close[t+1]-1",
            "benchmark": BENCH_TR,
            "stock_price_type": "adjusted_open",
            "benchmark_price_type": "close",
            "alignment_status": "ASYMMETRIC",
            "alignment_warning": True,
            "qualification": {
                "research_training": "allowed",
                "prediction_evaluation": "allowed",
                "trading_qualification": "requires_separate_audit",
            },
            "cs_zscore_norm_label": False,
            "winsorize": False,
            "entry": "T+1",
            "exit": "T+22",
            "aux_check_only": ["Y_H10", "Y_H42"],
            "task": "regression",
            "expr_h21": LABEL_EXPR_H21,
        }
    )
    cfg["label"] = label
    cfg["package"] = PACKAGE
    cfg["phase"] = PHASE
    cfg["paper"] = False
    cfg["live"] = False
    cfg["execution"] = {
        "requested_num_threads": -1,
        "effective_num_threads": 1,
        "predict_num_threads": 1,
        "reason": "Local Qlib macOS compatibility constraint. Single-thread execution enforced by Qlib.",
        "reproducibility": {
            "same_environment": "required",
            "same_config": "required",
            "bitwise_identity": "not_required",
            "numerical_tolerance": "documented",
        },
    }
    # 本阶段允许训练；仍禁止搜参 / Paper / Live / 改 Forward
    forbidden = list(cfg.get("forbidden") or [])
    forbidden = [x for x in forbidden if x not in ("本阶段训练/预测/回测",)]
    for item in ("搜参", "改 EP Forward", "Paper/Live", "覆盖 SH000300", "按 OOS 改特征/标签/窗口/超参"):
        if item not in forbidden:
            forbidden.append(item)
    cfg["forbidden"] = forbidden

    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(text, encoding="utf-8")
    (OUT / "updated_frozen_config.yaml").write_text(text, encoding="utf-8")
    # 同步 Updated_Frozen_Config.yaml（大写别名，若存在则覆盖）
    (OUT / "Updated_Frozen_Config.yaml").write_text(text, encoding="utf-8")
    return cfg


# ---------------------------------------------------------------------------
# 数据集 / 模型
# ---------------------------------------------------------------------------


def make_handler(fit_end: str) -> Alpha158:
    """构造 Alpha158：仅 DropnaLabel；标签为 Y_H21；无 CSZScoreNorm / Winsorize。"""
    return Alpha158(
        instruments=MARKET,
        start_time=HANDLER_START,
        end_time=HANDLER_END,
        freq="day",
        infer_processors=[],
        learn_processors=[{"class": "DropnaLabel"}],
        fit_start_time=IS_START,
        fit_end_time=fit_end,
        label=([LABEL_EXPR_H21], ["Y_H21"]),
    )


def make_dataset(handler: Alpha158, segments: Dict[str, Tuple[str, str]]) -> DatasetH:
    """DatasetH 包装。"""
    return DatasetH(handler=handler, segments=segments)


def train_earlystop(dataset: DatasetH, log_path: Path) -> Tuple[LGBModel, Dict[str, Any]]:
    """P1-A：Train+Valid 一次早停；返回模型与训练元数据。"""
    model = LGBModel(**dict(FROZEN_HP))
    evals: Dict[str, Any] = {}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    # R.start 提供 log_metrics 上下文，避免无 recorder 报错
    with R.start(experiment_name="LightGBM_Model_Research_v1_P1A"):
        model.fit(dataset, evals_result=evals, verbose_eval=50)
    elapsed = time.time() - t0
    booster = model.model
    best_it = int(booster.best_iteration) if booster.best_iteration else int(booster.current_iteration())
    meta = {
        "best_iteration": best_it,
        "current_iteration": int(booster.current_iteration()),
        "evals_result_keys": list(evals.keys()),
        "valid_best_score": None,
        "train_samples": None,
        "valid_samples": None,
        "elapsed_sec": elapsed,
        "effective_num_threads": int(model.params.get("num_threads", 1)),
        "params": dict(model.params),
        "seed": SEED,
        "hyperparam_fingerprint": hyperparam_fingerprint({"best_iteration": best_it}),
        "label_definition_hash": label_definition_hash(),
    }
    # 记录 valid l2 最优
    if "valid" in evals:
        for metric, series in evals["valid"].items():
            if series:
                best_idx = int(np.argmin(series)) if metric in ("l2", "rmse", "mse") else int(np.argmax(series))
                meta["valid_best_score"] = {
                    "metric": metric,
                    "best_index_0based": best_idx,
                    "best_value": float(series[best_idx]),
                    "n_evals": len(series),
                }
    # 样本数
    for seg, key in (("train", "train_samples"), ("valid", "valid_samples")):
        try:
            df = dataset.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
            meta[key] = int(len(df))
        except Exception as exc:  # noqa: BLE001
            meta[key] = "error:%s" % exc

    # 训练日志落盘
    log_obj = {
        "phase": "P1-A",
        "evals_result": {k: {mk: [float(x) for x in mv] for mk, mv in v.items()} for k, v in evals.items()},
        "meta": meta,
    }
    _write_json(log_path, log_obj)
    return model, meta


def train_fixed_rounds(dataset: DatasetH, num_boost_round: int, log_path: Path, tag: str) -> Tuple[LGBModel, Dict[str, Any]]:
    """P1-B：固定轮数、early_stopping_rounds=0（不再早停）。"""
    hp = dict(FROZEN_HP)
    hp["early_stopping_rounds"] = 0
    model = LGBModel(**hp)
    evals: Dict[str, Any] = {}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with R.start(experiment_name="LightGBM_Model_Research_v1_P1B_%s" % tag):
        model.fit(
            dataset,
            num_boost_round=num_boost_round,
            early_stopping_rounds=0,
            evals_result=evals,
            verbose_eval=100,
        )
    elapsed = time.time() - t0
    n_train = int(len(dataset.prepare("train", col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)))
    meta = {
        "tag": tag,
        "num_boost_round_requested": num_boost_round,
        "current_iteration": int(model.model.current_iteration()),
        "best_iteration_attr": int(model.model.best_iteration) if model.model.best_iteration else None,
        "train_samples": n_train,
        "elapsed_sec": elapsed,
        "early_stopping": False,
        "effective_num_threads": int(model.params.get("num_threads", 1)),
        "hyperparam_fingerprint": hyperparam_fingerprint({"num_boost_round": num_boost_round, "early_stopping": False}),
        "label_definition_hash": label_definition_hash(),
    }
    _write_json(log_path, {"phase": "P1-B", "tag": tag, "meta": meta, "evals_result_keys": list(evals.keys())})
    return model, meta


def save_model(model: LGBModel, out_dir: Path, meta: Dict[str, Any]) -> Dict[str, str]:
    """保存 booster + pickle + manifest。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    txt = out_dir / "model.txt"
    pkl = out_dir / "model.pkl"
    model.model.save_model(str(txt))
    with pkl.open("wb") as f:
        pickle.dump(model, f)
    _write_json(out_dir / "training_manifest.json", meta)
    return {"model_txt": str(txt), "model_pkl": str(pkl), "model_txt_sha256": _sha256(txt)}


def predict_segment(model: LGBModel, dataset: DatasetH, segment: str) -> pd.Series:
    """预测指定段；返回 MultiIndex Series。"""
    return model.predict(dataset, segment=segment)


def feature_importance_table(model: LGBModel, top_n: int = 40) -> pd.DataFrame:
    """Gain / split 重要性表。"""
    booster = model.model
    names = booster.feature_name()
    gain = booster.feature_importance(importance_type="gain")
    split = booster.feature_importance(importance_type="split")
    df = pd.DataFrame({"feature": names, "gain": gain, "split": split})
    df = df.sort_values("gain", ascending=False).reset_index(drop=True)
    df["rank_gain"] = np.arange(1, len(df) + 1)
    return df.head(top_n) if top_n else df


# ---------------------------------------------------------------------------
# 极值审计
# ---------------------------------------------------------------------------


def _panel_to_wide(series: pd.Series) -> pd.DataFrame:
    """(instrument, datetime) 或 (datetime, instrument) → 宽表 index=datetime, columns=instrument。"""
    s = series.copy()
    if not isinstance(s.index, pd.MultiIndex) or s.index.nlevels != 2:
        raise ValueError("期望双层 MultiIndex 面板")
    names = list(s.index.names)
    # Qlib 常见：instrument / datetime
    if names[0] in ("instrument", "symbol") or (names[1] in ("datetime", "date") and names[0] != "datetime"):
        w = s.unstack(level=0)
    elif names[0] in ("datetime", "date"):
        w = s.unstack(level=1)
    else:
        # 回退：若第一层像股票代码则 unstack(0)
        sample = str(s.index.get_level_values(0)[0])
        w = s.unstack(level=0) if sample.startswith(("SH", "SZ", "BJ")) else s.unstack(level=1)
    w.index = pd.DatetimeIndex(w.index)
    return w


def audit_label_extremes(cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """审计旧报告极值 + 新 Y_H21 极值；查价、factor、停牌线索；不删样本。"""
    from qlib.data import D as _D

    pit = qb.load_point_in_time_mask(MARKET, IS_START, OOS_END)
    pit.index = pd.DatetimeIndex(pit.index)

    # 新旧标签全窗
    se = "Ref($open, -22)/Ref($open, -1) - 1"
    y_stock = _D.features(_D.instruments(MARKET), [se], start_time=IS_START, end_time=OOS_END, freq="day")
    y_new = _D.features(_D.instruments(MARKET), [LABEL_EXPR_H21], start_time=IS_START, end_time=OOS_END, freq="day")
    old_b = _D.features([BENCH_PRICE], [se], start_time=IS_START, end_time=OOS_END, freq="day").droplevel(0)
    old_b.index = pd.DatetimeIndex(old_b.index)
    w = _panel_to_wide(y_stock.iloc[:, 0])
    wn = _panel_to_wide(y_new.iloc[:, 0])
    y_old = w.sub(old_b.iloc[:, 0].reindex(w.index), axis=0)
    mem = pit.reindex(index=wn.index, columns=wn.columns).fillna(False)

    def _extremes(mat: pd.DataFrame, mask: pd.DataFrame, k: int = 5) -> Dict[str, Any]:
        m = mat.where(mask)
        flat = m.stack(dropna=False)
        flat = flat[np.isfinite(flat.to_numpy(dtype=float))]
        if flat.empty:
            return {"min": None, "max": None, "abs_top": []}
        imin = flat.idxmin()
        imax = flat.idxmax()
        abs_top = flat.abs().nlargest(k)
        return {
            "min": {"datetime": _ds(imin[0]), "instrument": str(imin[1]), "value": float(flat.loc[imin])},
            "max": {"datetime": _ds(imax[0]), "instrument": str(imax[1]), "value": float(flat.loc[imax])},
            "abs_top": [
                {"datetime": _ds(i[0]), "instrument": str(i[1]), "value": float(flat.loc[i])} for i in abs_top.index
            ],
            "dist": _dist(flat.to_numpy(dtype=float)),
        }

    old_ext = _extremes(y_old, mem)
    new_ext = _extremes(wn, mem)

    def _case_study(inst: str, dt: str, label_kind: str) -> Dict[str, Any]:
        """单点极值：原始价 / factor / 停牌线索 / 入出场价。"""
        t = pd.Timestamp(dt)
        pos = {d: i for i, d in enumerate(cal)}
        if t not in pos:
            return {"error": "signal date not on calendar", "instrument": inst, "datetime": dt}
        i0 = pos[t]
        entry_i = i0 + 1
        exit_i = i0 + 1 + PRIMARY_H
        entry_d = cal[entry_i] if entry_i < len(cal) else None
        exit_d = cal[exit_i] if exit_i < len(cal) else None
        fields = ["$open", "$close", "$factor", "$volume", "$high", "$low"]
        # 取信号日前后窗口
        start = _ds(cal[max(0, i0 - 5)])
        end = _ds(cal[min(len(cal) - 1, exit_i + 5)] if exit_d is not None else cal[-1])
        px = _D.features([inst], fields, start_time=start, end_time=end, freq="day")
        px = px.droplevel(0) if isinstance(px.index, pd.MultiIndex) else px
        px.index = pd.DatetimeIndex(px.index)
        # 基准腿
        b_close = _D.features([BENCH_TR], ["$close"], start_time=start, end_time=end, freq="day").droplevel(0)
        b_close.index = pd.DatetimeIndex(b_close.index)
        b_old = _D.features([BENCH_PRICE], ["$open"], start_time=start, end_time=end, freq="day").droplevel(0)
        b_old.index = pd.DatetimeIndex(b_old.index)

        def _get(df, d, col):
            if d is None or d not in df.index:
                return None
            v = df.loc[d, col] if col in df.columns else None
            try:
                return float(v) if v is not None and np.isfinite(v) else None
            except Exception:  # noqa: BLE001
                return None

        stock_entry = _get(px, entry_d, "$open")
        stock_exit = _get(px, exit_d, "$open")
        factor_entry = _get(px, entry_d, "$factor")
        factor_exit = _get(px, exit_d, "$factor")
        vol_entry = _get(px, entry_d, "$volume")
        vol_exit = _get(px, exit_d, "$volume")
        # 停牌线索：volume==0 或 open 缺失
        suspend_flags = []
        for d in (entry_d, exit_d):
            if d is None:
                suspend_flags.append({"date": None, "suspect": True, "reason": "date_out_of_calendar"})
                continue
            o = _get(px, d, "$open")
            v = _get(px, d, "$volume")
            suspect = o is None or (v is not None and v <= 0)
            suspend_flags.append({"date": _ds(d), "open": o, "volume": v, "suspect_suspend": bool(suspect)})

        stock_ret = None if stock_entry in (None, 0) or stock_exit is None else stock_exit / stock_entry - 1.0
        h_entry = _get(b_close, entry_d, "$close")
        h_exit = _get(b_close, exit_d, "$close")
        h_ret = None if h_entry in (None, 0) or h_exit is None else h_exit / h_entry - 1.0
        old_entry = _get(b_old, entry_d, "$open")
        old_exit = _get(b_old, exit_d, "$open")
        old_ret = None if old_entry in (None, 0) or old_exit is None else old_exit / old_entry - 1.0

        # 复权一致性：raw ≈ adj/factor
        raw_open_entry = None
        if stock_entry is not None and factor_entry not in (None, 0):
            raw_open_entry = stock_entry / factor_entry
        # 公司行为线索：factor 在窗口内变化
        fac = px["$factor"].dropna() if "$factor" in px.columns else pd.Series(dtype=float)
        factor_changed = bool(fac.nunique() > 1) if len(fac) else None

        y_new_val = None
        y_old_val = None
        if stock_ret is not None and h_ret is not None:
            y_new_val = stock_ret - h_ret
        if stock_ret is not None and old_ret is not None:
            y_old_val = stock_ret - old_ret

        # 结论：有证据才标 data_error_suspect
        reasons_ok = []
        reasons_bad = []
        if stock_entry is None or stock_exit is None:
            reasons_bad.append("entry_or_exit_open_missing")
        if any(x.get("suspect_suspend") for x in suspend_flags):
            reasons_ok.append("suspend_or_zero_volume_clue_present_but_label_formula_defined_on_adj_open")
        if factor_changed:
            reasons_ok.append("factor_changed_in_window_corporate_action_likely_reflected_in_adj_open")
        if stock_ret is not None and abs(stock_ret) > 1.0:
            reasons_ok.append("stock_leg_abs_return_gt_100pct_possible_after_limit_up_chain_or_resume")
        # 数据完整性：两边价与基准可得且手算接近标签
        conclusion = "valid_extreme"
        if stock_entry is None or stock_exit is None or (label_kind == "new" and (h_entry is None or h_exit is None)):
            # 缺关键价格才怀疑数据错误；仍不自动删除
            conclusion = "data_error_suspect"
        out = {
            "instrument": inst,
            "signal_date": dt,
            "entry_date": _ds(entry_d),
            "exit_date": _ds(exit_d),
            "stock_open_entry": stock_entry,
            "stock_open_exit": stock_exit,
            "factor_entry": factor_entry,
            "factor_exit": factor_exit,
            "raw_open_entry_est": raw_open_entry,
            "volume_entry": vol_entry,
            "volume_exit": vol_exit,
            "factor_changed_in_window": factor_changed,
            "suspend_clues": suspend_flags,
            "stock_open_return": stock_ret,
            "H00300_close_return": h_ret,
            "SH000300_open_return": old_ret,
            "y_h21_manual": y_new_val,
            "y21_old_manual": y_old_val,
            "reasons_support_valid": reasons_ok,
            "reasons_support_error": reasons_bad,
            "conclusion": conclusion,
            "action": "retain_sample_no_winsorize_no_drop",
        }
        return out

    cases = []
    # 旧报告必须覆盖的两点
    cases.append({"ref": "old_report_max", **_case_study(OLD_EXTREME_MAX["instrument"], OLD_EXTREME_MAX["datetime"], "old")})
    cases.append({"ref": "old_report_min", **_case_study(OLD_EXTREME_MIN["instrument"], OLD_EXTREME_MIN["datetime"], "old")})
    # 新口径极值
    if new_ext.get("max"):
        cases.append({"ref": "new_Y_H21_max", **_case_study(new_ext["max"]["instrument"], new_ext["max"]["datetime"], "new")})
    if new_ext.get("min"):
        cases.append({"ref": "new_Y_H21_min", **_case_study(new_ext["min"]["instrument"], new_ext["min"]["datetime"], "new")})

    # 旧点在新口径下的值
    def _lookup(mat, dt, inst):
        try:
            v = mat.loc[pd.Timestamp(dt), inst]
            return float(v) if np.isfinite(v) else None
        except Exception:  # noqa: BLE001
            return None

    return {
        "old_label_benchmark": BENCH_PRICE,
        "new_label_benchmark": BENCH_TR,
        "old_report_targets": {"max": OLD_EXTREME_MAX, "min": OLD_EXTREME_MIN},
        "old_extremes_recomputed": old_ext,
        "new_Y_H21_extremes": new_ext,
        "old_points_under_new_label": {
            "max_point_new_value": _lookup(wn, OLD_EXTREME_MAX["datetime"], OLD_EXTREME_MAX["instrument"]),
            "min_point_new_value": _lookup(wn, OLD_EXTREME_MIN["datetime"], OLD_EXTREME_MIN["instrument"]),
        },
        "case_studies": cases,
        "policy": {
            "winsorize": False,
            "auto_drop_extremes": False,
            "cs_zscore_norm_label": False,
            "mark_error_only_with_evidence": True,
        },
        "overall_conclusion": (
            "valid_extreme"
            if all(c.get("conclusion") == "valid_extreme" for c in cases)
            else "mixed_see_cases"
        ),
    }


# ---------------------------------------------------------------------------
# 报告撰写
# ---------------------------------------------------------------------------


def write_p1a_reports(
    meta: Dict[str, Any],
    holdout_metrics: Dict[str, Any],
    fi_df: pd.DataFrame,
    extremes: Dict[str, Any],
    repro: Dict[str, Any],
    forward_check: Dict[str, Any],
    paths: Dict[str, str],
    purge_info: Dict[str, Any],
) -> None:
    """落盘 P1-A 全部 Markdown / Integrity JSON。"""
    integrity = {
        "package": PACKAGE,
        "phase": "P1-A",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "training_success": True,
        "best_iteration": meta["best_iteration"],
        "train_samples": meta["train_samples"],
        "valid_samples": meta["valid_samples"],
        "purge": purge_info,
        "hyperparams": FROZEN_HP,
        "hyperparam_fingerprint": meta["hyperparam_fingerprint"],
        "seed": SEED,
        "effective_num_threads": meta["effective_num_threads"],
        "predict_num_threads": 1,
        "label_definition_hash": meta["label_definition_hash"],
        "label": {
            "primary": "Y_H21",
            "expr": LABEL_EXPR_H21,
            "benchmark": BENCH_TR,
            "stock_price_type": "adjusted_open",
            "benchmark_price_type": "close",
            "alignment_status": "ASYMMETRIC",
            "alignment_warning": True,
            "qualification": {
                "research_training": "allowed",
                "prediction_evaluation": "allowed",
                "trading_qualification": "requires_separate_audit",
            },
        },
        "holdout": {
            "used_for_tuning": False,
            "retrain": False,
            **holdout_metrics,
        },
        "forward_untouched": forward_check.get("forward_untouched"),
        "forward_check_ref": paths.get("forward_check"),
        "paper": False,
        "live": False,
        "no_param_search": True,
        "model_paths": paths,
        "p1a_gate_checks": {
            "training_success": True,
            "best_iteration_frozen": meta["best_iteration"] is not None and meta["best_iteration"] > 0,
            "holdout_prediction_complete": bool(holdout_metrics.get("n_pred", 0) > 0),
            "extreme_audit_written": True,
            "no_param_search": True,
            "forward_untouched": bool(forward_check.get("forward_untouched")),
        },
    }
    checks = integrity["p1a_gate_checks"]
    integrity["p1a_verdict"] = "PASS" if all(checks.values()) else "FAIL"
    _write_json(OUT / "P1A_Model_Integrity.json", integrity)

    (OUT / "P1A_Training_Report.md").write_text(
        "\n".join(
            [
                "# P1-A Training Report",
                "",
                "## 冻结规格",
                "- 特征：Alpha158 only；宇宙：CSI300 PIT",
                "- 标签：Y_H21 = Stock_adjOpen[t+22]/Open[t+1]-1 − H00300_Close[t+22]/Close[t+1]-1",
                "- alignment_status: **ASYMMETRIC**（个股 Open vs 基准 Close）；不得宣称严格同步可交易总收益超额",
                "- 处理器：仅 DropnaLabel；无 CSZScoreNorm(label)；无 Winsorize；不删异常样本",
                "- 超参：loss=mse, lr=0.05, num_leaves=31, max_depth=-1, feature_fraction=0.8,",
                "  bagging_fraction=0.8, bagging_freq=5, lambda_l1=0, lambda_l2=1, min_data_in_leaf=100,",
                "  max_bin=255, num_boost_round=1000, early_stopping_rounds=100, seed=2026",
                "- effective/predict num_threads=1（macOS LGBModel 强制）",
                "",
                "## 切分与 purge",
                f"- Train 信号：{purge_info['train']['signal_start']} ~ {purge_info['train']['signal_end_purged']}（成熟截止 {purge_info['train']['maturity_cutoff']}）",
                f"- Valid 信号：{purge_info['valid']['signal_start']} ~ {purge_info['valid']['signal_end_purged']}（成熟截止 {purge_info['valid']['maturity_cutoff']}）",
                f"- Train 样本数：{meta['train_samples']}",
                f"- Valid 样本数：{meta['valid_samples']}",
                "",
                "## 早停结果",
                f"- **best_iteration（冻结）**：`{meta['best_iteration']}`",
                f"- valid best：`{json.dumps(meta.get('valid_best_score'), ensure_ascii=False)}`",
                f"- 训练耗时：{meta['elapsed_sec']:.1f}s",
                f"- hyperparam_fingerprint：`{meta['hyperparam_fingerprint']}`",
                f"- label_definition_hash：`{meta['label_definition_hash']}`",
                "",
                "## 约束事实",
                "- Paper=NO，Live=NO",
                "- 无搜参；Holdout/OOS 未参与调参",
                f"- Forward 未改：`{forward_check.get('forward_untouched')}`",
                "- trading_qualification：BLOCKED（requires_separate_audit）",
                "",
                f"## P1-A Gate：`{integrity['p1a_verdict']}`",
                "",
            ]
        ),
        encoding="utf-8",
    )

    (OUT / "P1A_Holdout_Report.md").write_text(
        "\n".join(
            [
                "# P1-A Holdout Report（2022）",
                "",
                "## 角色（冻结）",
                "- 使用 P1-A 早停模型**直接预测**，不重训、不调参",
                "- Holdout **未用于**确定 best_iteration 或任何超参",
                "",
                "## 预测完整性",
                f"- n_pred：{holdout_metrics.get('n_pred')}",
                f"- n_pred_finite：{holdout_metrics.get('n_pred_finite')}",
                f"- 日期范围：{holdout_metrics.get('pred_start')} ~ {holdout_metrics.get('pred_end')}",
                f"- 预测分布：`{json.dumps(holdout_metrics.get('pred_dist'), ensure_ascii=False)}`",
                "",
                "## IC / RankIC（仅报告，不回馈调参）",
                f"- IC mean：{holdout_metrics.get('ic_mean')}",
                f"- RankIC mean：{holdout_metrics.get('rank_ic_mean')}",
                f"- n_days：{holdout_metrics.get('n_ic_days')}",
                f"- n_eval_pairs：{holdout_metrics.get('n_eval_pairs')}",
                "",
                "## 标签对齐警告",
                "- alignment_status=ASYMMETRIC；本 Holdout IC 为研究评价，不构成可交易总收益超额证明",
                "",
            ]
        ),
        encoding="utf-8",
    )

    fi_lines = [
        "# Feature Importance Report（P1-A）",
        "",
        f"- 模型：P1-A earlystop；best_iteration={meta['best_iteration']}",
        "- importance_type：gain（主排序）+ split",
        "",
        "| rank | feature | gain | split |",
        "|---:|---|---:|---:|",
    ]
    for _, r in fi_df.iterrows():
        fi_lines.append("| %d | %s | %.6g | %.0f |" % (int(r["rank_gain"]), r["feature"], r["gain"], r["split"]))
    fi_lines += ["", "_P1-B 年度模型重要性可追加于同文件或分节。_", ""]
    (OUT / "Feature_Importance_Report.md").write_text("\n".join(fi_lines), encoding="utf-8")
    fi_df.to_csv(OUT / "evaluation" / "feature_importance_p1a.csv", index=False)

    # 极值审计 MD
    ext_lines = [
        "# Label Extreme Anomaly Audit",
        "",
        "## 政策",
        "- 无 Winsorize；不自动删除异常样本；仅在有证据时标记 data_error_suspect",
        "",
        "## 旧报告极值（SH000300 Open 口径）",
        f"- max≈{OLD_EXTREME_MAX['value']} @ {OLD_EXTREME_MAX['datetime']} {OLD_EXTREME_MAX['instrument']}",
        f"- min≈{OLD_EXTREME_MIN['value']} @ {OLD_EXTREME_MIN['datetime']} {OLD_EXTREME_MIN['instrument']}",
        "",
        "## 新 Y_H21 极值（H00300 Close 口径）",
        f"- recomputed old max/min：`{json.dumps(extremes.get('old_extremes_recomputed'), ensure_ascii=False, default=str)[:800]}...`",
        f"- new extremes：`{json.dumps(extremes.get('new_Y_H21_extremes'), ensure_ascii=False, default=str)[:800]}...`",
        "",
        f"## 总体结论：`{extremes.get('overall_conclusion')}`",
        "",
    ]
    for c in extremes.get("case_studies", []):
        ext_lines += [
            f"### Case: {c.get('ref')} / {c.get('instrument')} @ {c.get('signal_date')}",
            f"- conclusion: **{c.get('conclusion')}**",
            f"- entry/exit: {c.get('entry_date')} → {c.get('exit_date')}",
            f"- stock_open_return: {c.get('stock_open_return')}",
            f"- H00300_close_return: {c.get('H00300_close_return')}",
            f"- y_h21_manual: {c.get('y_h21_manual')}",
            f"- factor_changed: {c.get('factor_changed_in_window')}",
            f"- suspend_clues: `{json.dumps(c.get('suspend_clues'), ensure_ascii=False)}`",
            f"- action: {c.get('action')}",
            "",
        ]
    (OUT / "Label_Extreme_Anomaly_Audit.md").write_text("\n".join(ext_lines), encoding="utf-8")
    _write_json(OUT / "evaluation" / "label_extreme_anomaly_audit.json", extremes)

    (OUT / "Model_Reproducibility_Report.md").write_text(
        "\n".join(
            [
                "# Model Reproducibility Report",
                "",
                "## 要求（冻结）",
                "- 同环境、同配置、同线程（effective num_threads=1）可重复",
                "- 逐位一致 **非必须**；记录数值容差",
                "",
                "## P1-A 复现探针",
                f"- `{json.dumps(repro, ensure_ascii=False, indent=2)}`",
                "",
                "## 环境",
                f"- seed={SEED}",
                f"- effective_num_threads=1 / predict_num_threads=1",
                f"- hyperparam_fingerprint={meta['hyperparam_fingerprint']}",
                f"- label_definition_hash={meta['label_definition_hash']}",
                "",
            ]
        ),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main() -> int:
    """执行 P1-A → Gate →（PASS 则）P1-B；写 P1_gate.json。"""
    t_all = time.time()
    for sub in ("models/P1A_earlystop", "models", "evaluation", "audit", "config", "predictions"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)

    print("[P1] init qlib …")
    qlib.init(provider_uri=str(QLIB_DATA), region=REG_CN)

    # Forward 指纹：前
    fwd_before = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_before_p1.json", fwd_before)

    # ALSTM pred 指纹（只读，证明未改）
    alstm_sha_before = _sha256(ALSTM_PRED) if ALSTM_PRED.exists() else None

    print("[P1] update frozen config alignment …")
    update_frozen_config()

    cal = pd.DatetimeIndex(D.calendar(start_time="2016-01-01", end_time=HANDLER_END, freq="day"))
    train_cut = "2020-12-31"
    valid_cut = "2021-12-31"
    holdout_start, holdout_end = first_last_td(cal, 2022)
    train_start, _ = first_last_td(cal, 2017)
    valid_start, _ = first_last_td(cal, 2021)
    train_end_purged = _ds(last_kept_signal(cal, train_cut))
    valid_end_purged = _ds(last_kept_signal(cal, valid_cut))

    purge_info = {
        "rule": "exit_date = calendar[pos(signal)+1+H] ; keep iff exit_date <= maturity_cutoff",
        "H": PRIMARY_H,
        "train": {
            "signal_start": train_start,
            "signal_end_nominal": train_cut,
            "signal_end_purged": train_end_purged,
            "maturity_cutoff": train_cut,
        },
        "valid": {
            "signal_start": valid_start,
            "signal_end_nominal": valid_cut,
            "signal_end_purged": valid_end_purged,
            "maturity_cutoff": valid_cut,
        },
        "holdout": {"signal_start": holdout_start, "signal_end": holdout_end, "role": "predict_only_no_tune"},
    }

    # ---------- 极值审计（不依赖模型）----------
    print("[P1] label extreme anomaly audit …")
    extremes = audit_label_extremes(cal)

    # ---------- P1-A ----------
    print("[P1-A] build handler/dataset …")
    handler = make_handler(fit_end=train_end_purged)
    segments_a = {
        "train": (train_start, train_end_purged),
        "valid": (valid_start, valid_end_purged),
        "test": (holdout_start, holdout_end),  # Holdout 2022
    }
    ds_a = make_dataset(handler, segments_a)

    print("[P1-A] train with early stopping …")
    model_a, meta_a = train_earlystop(ds_a, OUT / "models" / "P1A_earlystop" / "train_log.json")
    best_iteration = int(meta_a["best_iteration"])
    paths_a = save_model(model_a, OUT / "models" / "P1A_earlystop", {**meta_a, "purge": purge_info})

    print("[P1-A] holdout predict …")
    pred_h = predict_segment(model_a, ds_a, "test")
    pred_h = pred_h.rename("score")
    pred_path = OUT / "predictions" / "holdout_2022.parquet"
    pred_h.to_frame().to_parquet(pred_path)
    # 标签用于 IC
    label_h = ds_a.prepare("test", col_set="label", data_key=DataHandlerLP.DK_I)
    if isinstance(label_h, pd.DataFrame):
        label_s = label_h.iloc[:, 0]
    else:
        label_s = label_h
    # 对齐
    common = pred_h.index.intersection(label_s.index)
    ic, ric, n_days = daily_ic(pred_h.loc[common], label_s.loc[common])
    holdout_metrics = {
        "n_pred": int(len(pred_h)),
        "n_pred_finite": int(np.isfinite(pred_h.to_numpy(dtype=float)).sum()),
        "pred_start": _ds(pred_h.index.get_level_values(0).min()),
        "pred_end": _ds(pred_h.index.get_level_values(0).max()),
        "pred_dist": _dist(pred_h.to_numpy(dtype=float)),
        "ic_mean": ic,
        "rank_ic_mean": ric,
        "n_ic_days": n_days,
        "n_eval_pairs": int(len(common)),
        "used_for_tuning": False,
    }
    _write_json(OUT / "evaluation" / "holdout_2022_metrics.json", holdout_metrics)

    fi_df = feature_importance_table(model_a, top_n=50)

    # 复现探针：同配置再 fit 一次，比较 Holdout 预测相关与 max abs diff（子集）
    print("[P1-A] reproducibility probe (2nd fit) …")
    try:
        model_a2, meta_a2 = train_earlystop(ds_a, OUT / "models" / "P1A_earlystop" / "train_log_repro.json")
        pred_h2 = predict_segment(model_a2, ds_a, "test")
        aligned = pd.concat([pred_h.rename("a"), pred_h2.rename("b")], axis=1).dropna()
        repro = {
            "best_iteration_run1": best_iteration,
            "best_iteration_run2": int(meta_a2["best_iteration"]),
            "best_iteration_match": int(meta_a2["best_iteration"]) == best_iteration,
            "pred_corr": float(aligned["a"].corr(aligned["b"])) if len(aligned) else None,
            "pred_max_abs_diff": float((aligned["a"] - aligned["b"]).abs().max()) if len(aligned) else None,
            "pred_mean_abs_diff": float((aligned["a"] - aligned["b"]).abs().mean()) if len(aligned) else None,
            "bitwise_identity_required": False,
            "tolerance_note": "同环境同配置同线程；逐位一致非必须",
            "n_compared": int(len(aligned)),
        }
        # 正式模型仍用第一次（已冻结路径）
    except Exception as exc:  # noqa: BLE001
        repro = {"error": str(exc), "traceback": traceback.format_exc()[-2000:]}

    fwd_after_a = snapshot_forward()
    forward_check_a = {
        "n_files_before": len(fwd_before),
        "n_files_after": len(fwd_after_a),
        "changed_files": sorted(k for k in set(fwd_before) | set(fwd_after_a) if fwd_before.get(k) != fwd_after_a.get(k)),
        "forward_untouched": fwd_before == fwd_after_a,
    }
    _write_json(OUT / "audit" / "forward_check_p1a.json", forward_check_a)

    alstm_sha_after_a = _sha256(ALSTM_PRED) if ALSTM_PRED.exists() else None
    alstm_untouched = alstm_sha_before == alstm_sha_after_a

    paths_report = {
        **paths_a,
        "holdout_pred": str(pred_path),
        "forward_check": str(OUT / "audit" / "forward_check_p1a.json"),
        "alstm_pred_sha256": alstm_sha_after_a,
        "alstm_pred_untouched": alstm_untouched,
    }
    write_p1a_reports(meta_a, holdout_metrics, fi_df, extremes, repro, forward_check_a, paths_report, purge_info)

    integrity = json.loads((OUT / "P1A_Model_Integrity.json").read_text(encoding="utf-8"))
    p1a_verdict = integrity["p1a_verdict"]
    print("[P1-A] verdict:", p1a_verdict, "best_iteration=", best_iteration)

    p1b_verdict = "SKIPPED"
    p1b_summary: Dict[str, Any] = {}
    oos_manifest: Dict[str, Any] = {}

    if p1a_verdict != "PASS":
        print("[P1] P1-A FAIL → 停止，不进入 P1-B")
    else:
        # ---------- P1-B ----------
        print("[P1-B] expanding annual retrain …")
        oos_years = {
            2023: {"maturity_cutoff": None, "predict": None},
            2024: {"maturity_cutoff": None, "predict": None},
            2025: {"maturity_cutoff": None, "predict": None},
            2026: {"maturity_cutoff": None, "predict": None},
        }
        # 填窗口
        pred_frames = []
        annual_rows = []
        fi_sections = ["", "## P1-B Annual Feature Importance (top 15 by gain)", ""]
        for y in (2023, 2024, 2025, 2026):
            cut = first_last_td(cal, y - 1)[1]
            # 2022 末按协议 2022-12-30
            if y == 2023:
                cut = "2022-12-30"
            pred_start = first_last_td(cal, y)[0]
            pred_end = OOS_END if y == 2026 else first_last_td(cal, y)[1]
            # 2026 预测末日不超过协议
            if y == 2026:
                pred_end = min(pd.Timestamp(pred_end), pd.Timestamp(OOS_END)).strftime("%Y-%m-%d")
            train_end = _ds(last_kept_signal(cal, cut))
            tag = "LGBM_%d" % y
            print(f"[P1-B] {tag}: train {train_start}~{train_end} (cut={cut}), predict {pred_start}~{pred_end}")

            # 每年独立 handler/dataset（fit_end 用该年训练末）
            h_y = make_handler(fit_end=train_end)
            segs = {
                "train": (train_start, train_end),
                "test": (pred_start, pred_end),
            }
            ds_y = make_dataset(h_y, segs)
            model_y, meta_y = train_fixed_rounds(
                ds_y,
                num_boost_round=best_iteration,
                log_path=OUT / "models" / tag / "train_log.json",
                tag=tag,
            )
            paths_y = save_model(
                model_y,
                OUT / "models" / tag,
                {
                    **meta_y,
                    "best_iteration_frozen_from_p1a": best_iteration,
                    "maturity_cutoff": cut,
                    "train_signal_end_purged": train_end,
                    "predict_start": pred_start,
                    "predict_end": pred_end,
                },
            )
            pred_y = predict_segment(model_y, ds_y, "test").rename("score")
            pred_y_path = OUT / "predictions" / ("pred_%d.parquet" % y)
            pred_y.to_frame().to_parquet(pred_y_path)
            pred_frames.append(pred_y.to_frame().assign(model_year=y))

            n_miss = int((~np.isfinite(pred_y.to_numpy(dtype=float))).sum())
            row = {
                "model": tag,
                "train_start": train_start,
                "train_end_purged": train_end,
                "maturity_cutoff": cut,
                "train_samples": meta_y["train_samples"],
                "num_boost_round": best_iteration,
                "early_stopping": False,
                "predict_start": pred_start,
                "predict_end": pred_end,
                "n_pred_rows": int(len(pred_y)),
                "n_pred_finite": int(np.isfinite(pred_y.to_numpy(dtype=float)).sum()),
                "n_pred_missing": n_miss,
                "model_path": paths_y["model_txt"],
                "pred_path": str(pred_y_path),
                "elapsed_sec": meta_y["elapsed_sec"],
            }
            annual_rows.append(row)
            oos_years[y] = row

            fi_y = feature_importance_table(model_y, top_n=15)
            fi_sections.append("### %s" % tag)
            fi_sections.append("| rank | feature | gain |")
            fi_sections.append("|---:|---|---:|")
            for _, r in fi_y.iterrows():
                fi_sections.append("| %d | %s | %.6g |" % (int(r["rank_gain"]), r["feature"], r["gain"]))
            fi_sections.append("")

        # 合并 OOS 预测
        oos_all = pd.concat(pred_frames, axis=0)
        oos_path = OUT / "predictions" / "prediction_oos.parquet"
        oos_all.to_parquet(oos_path)

        oos_manifest = {
            "package": PACKAGE,
            "phase": "P1-B",
            "best_iteration_frozen": best_iteration,
            "label_definition_hash": label_definition_hash(),
            "hyperparam_fingerprint": hyperparam_fingerprint({"num_boost_round": best_iteration, "early_stopping": False}),
            "prediction_oos_path": str(oos_path),
            "n_rows_merged": int(len(oos_all)),
            "years": {str(y): oos_years[y] for y in (2023, 2024, 2025, 2026)},
            "reproducible_load": "pd.read_parquet(prediction_oos_path)",
        }
        _write_json(OUT / "OOS_Prediction_Manifest.json", oos_manifest)

        (OUT / "P1B_Annual_Training_Report.md").write_text(
            "\n".join(
                [
                    "# P1-B Annual Training Report",
                    "",
                    f"- 固定 best_iteration（来自 P1-A）=`{best_iteration}`",
                    "- 不再早停（early_stopping_rounds=0）",
                    "- Expanding：每年用此前全部成熟标签重训",
                    "- 无搜参；未按 OOS/Holdout 改配置",
                    "",
                    "| Model | Train end (purged) | Maturity cutoff | Train N | Predict | Pred rows | Missing |",
                    "|---|---|---|---:|---|---:|---:|",
                ]
                + [
                    "| %s | %s | %s | %d | %s~%s | %d | %d |"
                    % (
                        r["model"],
                        r["train_end_purged"],
                        r["maturity_cutoff"],
                        r["train_samples"],
                        r["predict_start"],
                        r["predict_end"],
                        r["n_pred_rows"],
                        r["n_pred_missing"],
                    )
                    for r in annual_rows
                ]
                + [
                    "",
                    f"- 合并预测：`predictions/prediction_oos.parquet`（n={len(oos_all)}）",
                    "- Paper=NO，Live=NO；trading_qualification=BLOCKED",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        # 追加 FI
        fi_path = OUT / "Feature_Importance_Report.md"
        fi_path.write_text(fi_path.read_text(encoding="utf-8") + "\n".join(fi_sections), encoding="utf-8")

        # 更新复现报告（追加 P1-B 说明）
        repro_path = OUT / "Model_Reproducibility_Report.md"
        repro_path.write_text(
            repro_path.read_text(encoding="utf-8")
            + "\n".join(
                [
                    "## P1-B",
                    f"- 各年固定 num_boost_round={best_iteration}，early_stopping=False",
                    "- 同环境同配置同线程可重复；逐位一致非必须",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        p1b_ok = all(r["n_pred_rows"] > 0 and r["train_samples"] > 0 for r in annual_rows)
        p1b_verdict = "PASS" if p1b_ok else "FAIL"
        p1b_summary = {"annual": annual_rows, "n_oos_merged": int(len(oos_all)), "oos_path": str(oos_path)}

    # Forward / ALSTM 最终核对
    fwd_after = snapshot_forward()
    forward_check = {
        "n_files_before": len(fwd_before),
        "n_files_after": len(fwd_after),
        "changed_files": sorted(k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k)),
        "forward_untouched": fwd_before == fwd_after,
    }
    _write_json(OUT / "audit" / "forward_check_p1.json", forward_check)
    alstm_sha_after = _sha256(ALSTM_PRED) if ALSTM_PRED.exists() else None

    p1_verdict = "PASS" if (p1a_verdict == "PASS" and p1b_verdict == "PASS") else "FAIL"
    open_questions = [
        "ASYMMETRIC 标签（个股 Open vs H00300 Close）研究训练已允许；交易资格仍须独立审计",
        "COST_V1_CA 由 sibling 包处理；本包未实现账本",
        "P2/P3 未执行；等待 ChatGPT 裁决",
    ]

    gate = {
        "package": PACKAGE,
        "phase": "P1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "p1a_verdict": p1a_verdict,
        "p1b_verdict": p1b_verdict,
        "p1_verdict": p1_verdict,
        "best_iteration": best_iteration if p1a_verdict == "PASS" else None,
        "holdout_ic_mean": holdout_metrics.get("ic_mean"),
        "holdout_rank_ic_mean": holdout_metrics.get("rank_ic_mean"),
        "extreme_audit_conclusion": extremes.get("overall_conclusion"),
        "forward_untouched": forward_check["forward_untouched"],
        "alstm_pred_untouched": alstm_sha_before == alstm_sha_after,
        "paper": False,
        "live": False,
        "trading_qualification": "BLOCKED",
        "no_param_search": True,
        "no_backtest": True,
        "sh000300_overwritten": False,
        "p1b_summary": p1b_summary,
        "open_questions": open_questions,
        "runtime_sec": time.time() - t_all,
    }
    _write_json(OUT / "P1_gate.json", gate)
    # 同步更新 gate.json phase=P1（保留 P0 关键字段作引用）
    prev = {}
    if (OUT / "gate.json").exists():
        try:
            prev = json.loads((OUT / "gate.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            prev = {}
    merged = {**prev, **gate, "p0_verdict_ref": prev.get("p0_verdict"), "phase": "P1"}
    _write_json(OUT / "gate.json", merged)

    print("[P1] done:", json.dumps({k: gate[k] for k in ("p1a_verdict", "p1b_verdict", "p1_verdict", "best_iteration")}, ensure_ascii=False))
    return 0 if p1_verdict == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
