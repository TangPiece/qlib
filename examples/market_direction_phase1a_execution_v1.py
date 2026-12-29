#!/usr/bin/env python3
"""Market_Direction_Phase1A_Execution_v1

仅执行已授权的 Phase 1A：G0 只读核验、Train 拟合 B0/B1/B2、Validation 评价与 Bootstrap。
不训练额外模型，不改标签/门槛，不执行 1D/1B/1C，不改 Forward。
Paper=NO，Live=NO。
OOS 预测指标仅在预注册继续条件满足后计算一次。
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    matthews_corrcoef,
    roc_auc_score,
)

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_EXAMPLES.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402

PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
PACKAGE = "Market_Direction_Phase1A_Execution_v1"
ROOT = _QLIB_EXAMPLES / "factor_lab_output" / PROJECT
OUT = ROOT / PACKAGE
PARENT_LABELS = ROOT / "Direction_Label_And_Data_Qualification_v1" / "labels"
INTERP = OUT / "protocols" / "Phase1A_BaselineOnly_Gate_Interpretation_v1.md"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
CAL_PATH = QLIB_DATA / "calendars" / "day.txt"
BENCH = "SH000300"

H_GRID = (1, 5, 10, 21, 42, 63)
CLASSES = ("UP", "DOWN", "FLAT")
CLASS_INDEX = {c: i for i, c in enumerate(CLASSES)}
TRAIN_START, TRAIN_END = "2017-01-03", "2020-12-31"
VALID_START, VALID_END = "2021-01-04", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-17"
N_BOOT = 1000
SEED = 21
EPS = 1e-15
MIN_GROUP = 30
ECE_MAX = 0.10
YEAR_MIN_N = 100
VALID_MIN_N = 200


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, Path):
            return str(o)
        return str(o)

    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=_default), encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块计算文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """只读记录 EP Forward 目录指纹。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def snapshot_parent_labels() -> Dict[str, str]:
    """只读记录父包方向标签指纹。"""
    names = (
        "market_direction_labels.parquet",
        "stock_direction_labels.parquet",
        "label_validation_report.json",
    )
    return {name: _sha256(PARENT_LABELS / name) for name in names}


def load_calendar() -> List[str]:
    """读取交易日历。"""
    return [x.strip() for x in CAL_PATH.read_text(encoding="utf-8").splitlines() if x.strip()]


def period_of(day: str) -> str:
    """按冻结切分给信号日分期。"""
    if TRAIN_START <= day <= TRAIN_END:
        return "train"
    if VALID_START <= day <= VALID_END:
        return "valid"
    if OOS_START <= day <= OOS_END:
        return "oos"
    return "other"


def protect_prob(p: np.ndarray) -> np.ndarray:
    """评价前统一概率保护并重新归一。"""
    q = np.maximum(np.asarray(p, dtype=float), EPS)
    s = q.sum(axis=-1, keepdims=True)
    return q / s


def laplace_probs(labels: Sequence[str]) -> np.ndarray:
    """三类 Laplace 平滑：p_c=(n_c+1)/(n+3)。"""
    counts = np.ones(3, dtype=float)  # 加一先验
    for y in labels:
        if y in CLASS_INDEX:
            counts[CLASS_INDEX[y]] += 1.0
    # 上面 ones 已含 +1，分母应为 n+3
    n = float(len(labels))
    return counts / (n + 3.0)


def logloss(y: np.ndarray, p: np.ndarray) -> float:
    """自然对数 Log Loss。"""
    pp = protect_prob(p)
    idx = y.astype(int)
    return float(-np.mean(np.log(pp[np.arange(len(idx)), idx])))


def brier(y: np.ndarray, p: np.ndarray) -> float:
    """多分类 Brier：sum_c (p_c-y_c)^2 的样本均值。"""
    pp = protect_prob(p)
    oh = np.zeros_like(pp)
    oh[np.arange(len(y)), y.astype(int)] = 1.0
    return float(np.mean(np.sum((pp - oh) ** 2, axis=1)))


def ece_maxclass(y: np.ndarray, p: np.ndarray) -> float:
    """最大类置信度、10 等宽箱 ECE。"""
    pp = protect_prob(p)
    conf = pp.max(axis=1)
    pred = pp.argmax(axis=1)  # 并列时取固定类别顺序中最先者
    acc = (pred == y.astype(int)).astype(float)
    n = len(y)
    total = 0.0
    for b in range(10):
        lo, hi = b / 10.0, (b + 1) / 10.0
        if b < 9:
            mask = (conf >= lo) & (conf < hi)
        else:
            mask = (conf >= lo) & (conf <= hi)
        nb = int(mask.sum())
        if nb == 0:
            continue
        total += (nb / n) * abs(float(acc[mask].mean()) - float(conf[mask].mean()))
    return float(total)


def aux_metrics(y: np.ndarray, p: np.ndarray) -> Dict[str, Any]:
    """辅助分类指标；缺类时记不可验证。"""
    pp = protect_prob(p)
    pred = pp.argmax(axis=1)
    present = sorted(set(int(v) for v in y.tolist()))
    out: Dict[str, Any] = {
        "accuracy": float(accuracy_score(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)),
        "macro_f1": float(f1_score(y, pred, average="macro", labels=[0, 1, 2], zero_division=0)),
        "mcc": float(matthews_corrcoef(y, pred)) if len(present) > 1 else None,
        "roc_auc_ovr": None,
        "pr_auc_note": "主 Gate 不使用 PR-AUC；缺类时记不可验证",
        "n_classes_present": len(present),
    }
    try:
        if len(present) >= 2:
            out["roc_auc_ovr"] = float(
                roc_auc_score(y, pp, multi_class="ovr", labels=[0, 1, 2], average="macro")
            )
    except Exception:
        out["roc_auc_ovr"] = None
        out["roc_auc_status"] = "不可验证"
    return out


def metric_bundle(y: np.ndarray, p: np.ndarray) -> Dict[str, Any]:
    """主指标 + 辅助指标。"""
    rec = {
        "n": int(len(y)),
        "logloss": logloss(y, p),
        "brier": brier(y, p),
        "ece": ece_maxclass(y, p),
        "class_counts": {CLASSES[i]: int((y == i).sum()) for i in range(3)},
    }
    rec.update(aux_metrics(y, p))
    return rec


def circular_block_indices(n: int, block_len: int, rng: np.random.Generator) -> Tuple[np.ndarray, List[int]]:
    """固定长度 circular block bootstrap，返回截断后的下标与区块起点。"""
    n_blocks = int(math.ceil(n / block_len))
    starts = [int(x) for x in rng.integers(0, n, size=n_blocks)]
    idx: List[int] = []
    for s in starts:
        for k in range(block_len):
            idx.append((s + k) % n)
            if len(idx) >= n:
                return np.asarray(idx[:n], dtype=int), starts
    return np.asarray(idx[:n], dtype=int), starts


def percentile_ci(values: np.ndarray) -> Dict[str, float]:
    """95% 线性插值百分位区间。"""
    lo, hi = np.quantile(values, [0.025, 0.975], method="linear")
    return {"p025": float(lo), "p975": float(hi), "mean": float(np.mean(values))}


def load_market_close(cal: List[str]) -> pd.Series:
    """读取 CSI300 归一化复权收盘价，保留 MA200 预热。"""
    qb.init_qlib(str(QLIB_DATA))
    from qlib.data import D

    start = "2015-01-01"
    raw = D.features([BENCH], ["$close"], start_time=start, end_time=OOS_END, freq="day")
    s = raw.droplevel(0)["$close"].copy()
    s.index = pd.DatetimeIndex(s.index).strftime("%Y-%m-%d")
    return s.reindex(cal)


def build_features(close: pd.Series) -> pd.DataFrame:
    """仅用 T 及以前收盘价计算 Trend_21 与冻结 MA 状态。"""
    c = close.astype(float)
    feat = pd.DataFrame({"close": c})
    feat["trend_21"] = c / c.shift(21) - 1.0
    feat["ma50"] = c.rolling(50, min_periods=50).mean()
    feat["ma200"] = c.rolling(200, min_periods=200).mean()
    bull = (feat["close"] > feat["ma200"]) & (feat["ma50"] > feat["ma200"])
    bear = (feat["close"] < feat["ma200"]) & (feat["ma50"] < feat["ma200"])
    state = np.full(len(feat), "SIDEWAYS", dtype=object)
    ready = feat["ma50"].notna() & feat["ma200"].notna() & feat["close"].notna()
    state[ready & bull.to_numpy()] = "BULL"
    state[ready & bear.to_numpy()] = "BEAR"
    state[~ready.to_numpy()] = "UNREADY"
    feat["ma_state"] = state
    mom = np.full(len(feat), "FLAT_MOM", dtype=object)
    tr = feat["trend_21"].to_numpy()
    mom[np.isfinite(tr) & (tr > 0)] = "UP_MOM"
    mom[np.isfinite(tr) & (tr < 0)] = "DOWN_MOM"
    feat["trend_group"] = mom
    return feat


def g0_audit(labels: pd.DataFrame, feat: pd.DataFrame, cal: List[str]) -> Dict[str, Any]:
    """G0：只读核验标签、Purging、对齐与特征可用性。"""
    cal_index = {d: i for i, d in enumerate(cal)}
    df = labels.copy()
    df["signal_date"] = df["signal_date"].astype(str)
    out: Dict[str, Any] = {
        "n_rows": int(len(df)),
        "horizons": {},
        "feature_missing": {},
        "align_fail_total": 0,
        "purge_leak_total": 0,
    }
    research = df[df["signal_date"].map(period_of) != "other"]
    feat_sub = feat.reindex(research["signal_date"])
    out["feature_missing"] = {
        "n_research_days": int(len(research)),
        "trend_21_missing": int(feat_sub["trend_21"].isna().sum()),
        "ma_unready": int((feat_sub["ma_state"] == "UNREADY").sum()),
        "close_missing": int(feat_sub["close"].isna().sum()),
    }
    for h in H_GRID:
        rec: Dict[str, Any] = {"periods": {}, "align_fail": 0}
        mature = df[f"h{h}_mature"] == True  # noqa: E712
        for row in df.loc[mature].itertuples(index=False):
            d = str(row.signal_date)
            i = cal_index.get(d)
            if i is None or i + h >= len(cal) or str(getattr(row, f"h{h}_exit_date")) != cal[i + h]:
                rec["align_fail"] += 1
        out["align_fail_total"] += rec["align_fail"]
        for period, start, end, nxt in (
            ("train", TRAIN_START, TRAIN_END, VALID_START),
            ("valid", VALID_START, VALID_END, OOS_START),
            ("oos", OOS_START, OOS_END, None),
        ):
            sub = df[(df["signal_date"] >= start) & (df["signal_date"] <= end)].copy()
            exit_dates = sub[f"h{h}_exit_date"].astype(str)
            if nxt is not None:
                cross = sub[f"h{h}_exit_date"].isna() | (exit_dates >= nxt) | (exit_dates == "None") | (exit_dates == "nan")
                keep = sub.loc[~cross]
                leak = int(((keep[f"h{h}_exit_date"].astype(str) >= nxt)).sum()) if len(keep) else 0
            else:
                keep = sub
                leak = 0
                cross = pd.Series(False, index=sub.index)
            labeled = keep[keep[f"h{h}_label"].notna()]
            rec["periods"][period] = {
                "n_signal": int(len(sub)),
                "n_purged": int(cross.sum()) if nxt is not None else 0,
                "n_kept": int(len(keep)),
                "n_labeled_kept": int(len(labeled)),
                "n_missing_label_kept": int(keep[f"h{h}_label"].isna().sum()),
                "last_kept_signal": None if keep.empty else str(keep["signal_date"].max()),
                "last_kept_exit": None
                if keep.empty
                else str(keep.loc[keep["signal_date"].idxmax(), f"h{h}_exit_date"]),
                "leak_hits": leak,
            }
            out["purge_leak_total"] += leak
        rec["n_mature"] = int(mature.sum())
        rec["n_labeled"] = int((mature & df[f"h{h}_label"].notna()).sum())
        out["horizons"][str(h)] = rec
    h21 = out["horizons"]["21"]["periods"]
    checks = {
        "label_rows_2418": out["n_rows"] == 2418,
        "align_fail_0": out["align_fail_total"] == 0,
        "purge_leak_0": out["purge_leak_total"] == 0,
        "h21_train_labeled_953": h21["train"]["n_labeled_kept"] == 953,
        "h21_valid_labeled_464": h21["valid"]["n_labeled_kept"] == 464,
        "h21_valid_n_ge_200": h21["valid"]["n_labeled_kept"] >= VALID_MIN_N,
        "close_missing_0": out["feature_missing"]["close_missing"] == 0,
        "trend_missing_0": out["feature_missing"]["trend_21_missing"] == 0,
        "ma_unready_0": out["feature_missing"]["ma_unready"] == 0,
    }
    out["checks"] = checks
    out["status"] = "PASS" if all(checks.values()) else "FAIL"
    return out


def fit_baselines(train_df: pd.DataFrame, h: int) -> Dict[str, Any]:
    """只在 Train 保留且已标注样本上拟合 B0/B1/B2。"""
    y = train_df[f"h{h}_label"].astype(str)
    b0 = laplace_probs(y.tolist())
    b1_maps: Dict[str, Any] = {}
    for g, sub in train_df.groupby("trend_group"):
        labs = sub[f"h{h}_label"].astype(str).tolist()
        fallback = len(labs) < MIN_GROUP or g == "FLAT_MOM"
        b1_maps[str(g)] = {
            "n": int(len(labs)),
            "fallback_b0": bool(fallback),
            "probs": (b0 if fallback else laplace_probs(labs)).tolist(),
            "counts": {c: int((sub[f"h{h}_label"] == c).sum()) for c in CLASSES},
        }
    b2_maps: Dict[str, Any] = {}
    for g, sub in train_df.groupby("ma_state"):
        labs = sub[f"h{h}_label"].astype(str).tolist()
        fallback = len(labs) < MIN_GROUP or g == "UNREADY"
        b2_maps[str(g)] = {
            "n": int(len(labs)),
            "fallback_b0": bool(fallback),
            "probs": (b0 if fallback else laplace_probs(labs)).tolist(),
            "counts": {c: int((sub[f"h{h}_label"] == c).sum()) for c in CLASSES},
        }
    return {
        "horizon": h,
        "n_train": int(len(train_df)),
        "b0_probs": b0.tolist(),
        "b0_counts": {c: int((y == c).sum()) for c in CLASSES},
        "b1": b1_maps,
        "b2": b2_maps,
        "flat_prior_note": "若 Train 无 FLAT，平滑后的 FLAT 概率仅为加一先验",
    }


def predict_row(maps: Dict[str, Any], group: str, kind: str, b0: np.ndarray) -> np.ndarray:
    """按预注册回退规则给出一组概率。"""
    table = maps[kind]
    if group not in table:
        return b0
    return np.asarray(table[group]["probs"], dtype=float)


def attach_predictions(df: pd.DataFrame, fitted: Dict[str, Any]) -> pd.DataFrame:
    """把冻结映射应用到任意时期，不重估。"""
    b0 = np.asarray(fitted["b0_probs"], dtype=float)
    out = df.copy()
    p0, p1, p2 = [], [], []
    for row in out.itertuples(index=False):
        p0.append(b0)
        p1.append(predict_row(fitted, str(row.trend_group), "b1", b0))
        p2.append(predict_row(fitted, str(row.ma_state), "b2", b0))
    out["p_b0"] = p0
    out["p_b1"] = p1
    out["p_b2"] = p2
    return out


def period_frame(
    labels: pd.DataFrame, feat: pd.DataFrame, h: int, period: str, apply_purge: bool = True
) -> pd.DataFrame:
    """构造某期评价样本：先 purge，再保留已标注。"""
    start, end, nxt = {
        "train": (TRAIN_START, TRAIN_END, VALID_START),
        "valid": (VALID_START, VALID_END, OOS_START),
        "oos": (OOS_START, OOS_END, None),
    }[period]
    sub = labels[(labels["signal_date"] >= start) & (labels["signal_date"] <= end)].copy()
    if apply_purge and nxt is not None:
        exit_dates = sub[f"h{h}_exit_date"].astype(str)
        cross = sub[f"h{h}_exit_date"].isna() | (exit_dates >= nxt)
        sub = sub.loc[~cross]
    sub = sub[sub[f"h{h}_label"].notna()].copy()
    sub = sub.merge(feat.reset_index().rename(columns={"index": "signal_date"}), on="signal_date", how="left")
    sub["y"] = sub[f"h{h}_label"].map(CLASS_INDEX)
    return sub.sort_values("signal_date").reset_index(drop=True)


def eval_period(df: pd.DataFrame) -> Dict[str, Any]:
    """评价某一期三个基线。"""
    y = df["y"].to_numpy()
    out = {}
    for name in ("b0", "b1", "b2"):
        p = np.vstack(df[f"p_{name}"].to_list())
        out[name] = metric_bundle(y, p)
    return out


def yearly_eval(df: pd.DataFrame) -> Dict[str, Any]:
    """分年度评价，B0 仍使用 Train 映射。"""
    out: Dict[str, Any] = {}
    tmp = df.copy()
    tmp["year"] = tmp["signal_date"].str[:4]
    for year, g in tmp.groupby("year"):
        out[str(year)] = eval_period(g.reset_index(drop=True))
        out[str(year)]["n"] = int(len(g))
    return out


def run_bootstrap(df: pd.DataFrame, h: int, tag: str) -> Dict[str, Any]:
    """对固定预测做 circular block bootstrap，并保存复现记录。"""
    n = len(df)
    L = h
    rng = np.random.Generator(np.random.PCG64(SEED))
    y = df["y"].to_numpy()
    p = {k: np.vstack(df[f"p_{k}"].to_list()) for k in ("b0", "b1", "b2")}
    dates = df["signal_date"].astype(str).tolist()
    recs = []
    store = {f"{m}_{k}": [] for m in ("logloss", "brier", "ece") for k in ("b0", "b1", "b2")}
    deltas = {
        "b1_minus_b0_logloss": [],
        "b1_minus_b0_brier": [],
        "b2_minus_b0_logloss": [],
        "b2_minus_b0_brier": [],
        "b1_minus_b2_logloss": [],
        "b1_minus_b2_brier": [],
        "b2_minus_b1_logloss": [],
        "b2_minus_b1_brier": [],
    }
    for b in range(N_BOOT):
        idx, starts = circular_block_indices(n, L, rng)
        yb = y[idx]
        mb = {k: metric_bundle(yb, p[k][idx]) for k in ("b0", "b1", "b2")}
        for k in ("b0", "b1", "b2"):
            store[f"logloss_{k}"].append(mb[k]["logloss"])
            store[f"brier_{k}"].append(mb[k]["brier"])
            store[f"ece_{k}"].append(mb[k]["ece"])
        deltas["b1_minus_b0_logloss"].append(mb["b1"]["logloss"] - mb["b0"]["logloss"])
        deltas["b1_minus_b0_brier"].append(mb["b1"]["brier"] - mb["b0"]["brier"])
        deltas["b2_minus_b0_logloss"].append(mb["b2"]["logloss"] - mb["b0"]["logloss"])
        deltas["b2_minus_b0_brier"].append(mb["b2"]["brier"] - mb["b0"]["brier"])
        deltas["b1_minus_b2_logloss"].append(mb["b1"]["logloss"] - mb["b2"]["logloss"])
        deltas["b1_minus_b2_brier"].append(mb["b1"]["brier"] - mb["b2"]["brier"])
        deltas["b2_minus_b1_logloss"].append(mb["b2"]["logloss"] - mb["b1"]["logloss"])
        deltas["b2_minus_b1_brier"].append(mb["b2"]["brier"] - mb["b1"]["brier"])
        recs.append(
            {
                "replicate_id": b,
                "pair_id": f"{tag}_H{h}_B{b}",
                "block_starts": starts,
                "sampled_dates": [dates[i] for i in idx],
                "n_effective": int(n),
            }
        )
    ci = {k: percentile_ci(np.asarray(v, dtype=float)) for k, v in store.items()}
    dci = {k: percentile_ci(np.asarray(v, dtype=float)) for k, v in deltas.items()}
    point = eval_period(df)
    return {
        "tag": tag,
        "horizon": h,
        "block_length": L,
        "n": n,
        "n_bootstrap": N_BOOT,
        "seed": SEED,
        "rng": "numpy.random.Generator(numpy.random.PCG64)",
        "numpy_version": np.__version__,
        "point": point,
        "metric_ci": ci,
        "delta_ci": dci,
        "replicates": recs,
    }


def judge_vs_b0(point: Dict[str, Any], boot: Dict[str, Any], challenger: str) -> Dict[str, Any]:
    """按冻结规则判定某基线相对 B0 的 G1。"""
    ch, b0 = point[challenger], point["b0"]
    d_ll = boot["delta_ci"][f"{challenger}_minus_b0_logloss"]
    d_br = boot["delta_ci"][f"{challenger}_minus_b0_brier"]
    point_better = (ch["logloss"] < b0["logloss"]) and (ch["brier"] < b0["brier"])
    ece_ok = ch["ece"] <= ECE_MAX
    ci_ok = (d_ll["p975"] < 0) and (d_br["p975"] < 0)
    if point_better and ece_ok and ci_ok:
        status = "PASS"
    elif point_better:
        status = "CONDITIONAL"
    else:
        status = "FAIL"
    return {
        "status": status,
        "point_better_logloss_brier": point_better,
        "ece_ok": ece_ok,
        "ci_ok": ci_ok,
        "challenger_logloss": ch["logloss"],
        "b0_logloss": b0["logloss"],
        "challenger_brier": ch["brier"],
        "b0_brier": b0["brier"],
        "challenger_ece": ch["ece"],
        "delta_logloss_ci": d_ll,
        "delta_brier_ci": d_br,
        "delta_logloss_point": ch["logloss"] - b0["logloss"],
        "delta_brier_point": ch["brier"] - b0["brier"],
    }


def judge_g3(yearly: Dict[str, Any], challenger: str) -> Dict[str, Any]:
    """G3：年度 Log Loss 相对同一套 Train-B0。"""
    years = {}
    insufficient = False
    worse_cap = False
    n_better = 0
    for year in ("2021", "2022"):
        rec = yearly.get(year)
        if rec is None or rec["n"] < YEAR_MIN_N:
            insufficient = True
            years[year] = {"status": "不可验证", "n": None if rec is None else rec["n"]}
            continue
        ll_c = rec[challenger]["logloss"]
        ll_b0 = rec["b0"]["logloss"]
        better = ll_c < ll_b0
        cap_ok = ll_c <= 1.05 * ll_b0
        if better:
            n_better += 1
        if not cap_ok:
            worse_cap = True
        years[year] = {
            "n": rec["n"],
            "challenger_logloss": ll_c,
            "train_b0_logloss": ll_b0,
            "better_than_b0": better,
            "within_1_05_b0": cap_ok,
        }
    if insufficient or worse_cap or n_better < 1:
        status = "FAIL"
    else:
        status = "PASS"
    return {"status": status, "years": years, "n_years_better": n_better}


def line_g1(g1_b1: Dict[str, Any], g1_b2: Dict[str, Any]) -> str:
    """线级 G1 预注册汇总。"""
    if g1_b1["status"] == "PASS" or g1_b2["status"] == "PASS":
        return "PASS"
    if g1_b1["point_better_logloss_brier"] or g1_b2["point_better_logloss_brier"]:
        return "CONDITIONAL"
    return "FAIL"


def line_g3(g3_b1: Dict[str, Any], g3_b2: Dict[str, Any]) -> str:
    """线级 G3 预注册汇总。"""
    if g3_b1["status"] == "PASS" or g3_b2["status"] == "PASS":
        return "PASS"
    return "FAIL"


def overall_verdict(g0: str, g1: str, g2: str, g3: str, g4: str) -> str:
    """总 Gate。G2 结构性 FAIL 时最高 CONDITIONAL。"""
    if g0 != "PASS" or g4 != "PASS":
        return "FAIL"
    if g1 == "FAIL":
        return "FAIL"
    if g1 == "PASS" and g2 == "PASS" and g3 == "PASS":
        return "PASS"
    return "CONDITIONAL"


def write_report(payload: Dict[str, Any]) -> None:
    """根据落盘结果写 REPORT。"""
    g = payload["gates"]
    h21 = payload["metrics"]["21"]["valid"]
    lines = [
        f"# {PACKAGE}",
        "",
        f"- 总 Gate：**{payload['verdict']}**",
        f"- 授权：AUTHORIZED_PHASE1A_ONLY",
        f"- G0={g['G0']} G1={g['G1']} G2={g['G2']} G3={g['G3']} G4={g['G4']}",
        f"- Paper=NO；Live=NO；Forward 未改：{payload['forward_untouched']}",
        f"- 未训练额外模型；未执行 1D/1B/1C",
        f"- OOS 评价执行：{payload['oos_evaluated']}",
        f"- OOS 依据：{payload['oos_reason']}",
        "",
        "## 预测能力 / 增量 / 稳定性",
        "",
        f"- 预测能力（相对 B0）：{g['G1']}",
        f"- 相对 B1/B2 增量：{g['G2']}（{payload['g2_reason']}）",
        f"- 时间稳定性：{g['G3']}",
        f"- 进一步研究资格：{payload['further_research_eligible']}",
        "",
        "## H=21 Validation 主结果",
        "",
        f"- B0 LogLoss={h21['b0']['logloss']:.6f} Brier={h21['b0']['brier']:.6f} ECE={h21['b0']['ece']:.6f}",
        f"- B1 LogLoss={h21['b1']['logloss']:.6f} Brier={h21['b1']['brier']:.6f} ECE={h21['b1']['ece']:.6f}",
        f"- B2 LogLoss={h21['b2']['logloss']:.6f} Brier={h21['b2']['brier']:.6f} ECE={h21['b2']['ece']:.6f}",
        "",
        "任一单项成立不代表具备实战或交易资格。",
        "",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    """执行 Phase 1A 基线研究。"""
    if not INTERP.exists():
        raise RuntimeError("missing pre-registered gate interpretation")
    OUT.mkdir(parents=True, exist_ok=True)
    for sub in ("audits", "metrics", "bootstrap", "models", "predictions"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)

    forward_before = snapshot_forward()
    labels_before = snapshot_parent_labels()
    cal = load_calendar()
    labels = pd.read_parquet(PARENT_LABELS / "market_direction_labels.parquet")
    labels["signal_date"] = labels["signal_date"].astype(str)
    close = load_market_close(cal)
    feat = build_features(close)
    feat.index.name = "signal_date"

    g0 = g0_audit(labels, feat, cal)
    _write_json(OUT / "audits" / "g0_audit.json", g0)

    fitted_all = {}
    metrics_all: Dict[str, Any] = {}
    yearly_all: Dict[str, Any] = {}
    boot_summary: Dict[str, Any] = {}
    pred_rows = []

    for h in H_GRID:
        train_df = period_frame(labels, feat, h, "train")
        fitted = fit_baselines(train_df, h)
        fitted_all[str(h)] = fitted
        metrics_all[str(h)] = {}
        yearly_all[str(h)] = {}
        for period in ("train", "valid"):
            frame = attach_predictions(period_frame(labels, feat, h, period), fitted)
            metrics_all[str(h)][period] = eval_period(frame)
            yearly_all[str(h)][period] = yearly_eval(frame)
            for row in frame.itertuples(index=False):
                pred_rows.append(
                    {
                        "horizon": h,
                        "period": period,
                        "signal_date": row.signal_date,
                        "label": getattr(row, f"h{h}_label"),
                        "trend_group": row.trend_group,
                        "ma_state": row.ma_state,
                        "p_b0": list(map(float, row.p_b0)),
                        "p_b1": list(map(float, row.p_b1)),
                        "p_b2": list(map(float, row.p_b2)),
                    }
                )
        # Validation bootstrap：确认性 H=21 与描述性其余 H 均独立初始化种子 21
        valid_frame = attach_predictions(period_frame(labels, feat, h, "valid"), fitted)
        boot = run_bootstrap(valid_frame, h, "valid")
        reps = boot.pop("replicates")
        _write_json(OUT / "bootstrap" / f"valid_h{h}_replicates.json", {
            "horizon": h,
            "n_replicates": len(reps),
            "rng": boot["rng"],
            "numpy_version": boot["numpy_version"],
            "seed": SEED,
            "block_length": h,
            "replicates": reps,
        })
        boot_summary[str(h)] = boot

    _write_json(OUT / "models" / "baseline_maps.json", fitted_all)
    _write_json(OUT / "metrics" / "period_metrics.json", metrics_all)
    _write_json(OUT / "metrics" / "yearly_metrics.json", yearly_all)
    _write_json(OUT / "metrics" / "bootstrap_valid_summary.json", boot_summary)
    pd.DataFrame(pred_rows).to_parquet(OUT / "predictions" / "train_valid_predictions.parquet", index=False)

    h21_point = metrics_all["21"]["valid"]
    h21_boot = boot_summary["21"]
    g1_b1 = judge_vs_b0(h21_point, h21_boot, "b1")
    g1_b2 = judge_vs_b0(h21_point, h21_boot, "b2")
    g3_b1 = judge_g3(yearly_all["21"]["valid"], "b1")
    g3_b2 = judge_g3(yearly_all["21"]["valid"], "b2")
    g1 = line_g1(g1_b1, g1_b2)
    g2 = "FAIL"
    g2_reason = "NO_AUTHORIZED_CHALLENGER_BEYOND_B1_B2"
    g3 = line_g3(g3_b1, g3_b2)
    g0_status = g0["status"]

    oos_continue = g0_status == "PASS" and g1 == "PASS" and g2 == "PASS" and g3 == "PASS"
    oos_metrics = None
    if oos_continue:
        oos_metrics = {}
        for h in H_GRID:
            frame = attach_predictions(period_frame(labels, feat, h, "oos"), fitted_all[str(h)])
            oos_metrics[str(h)] = eval_period(frame)
        _write_json(OUT / "metrics" / "oos_metrics.json", oos_metrics)
        oos_reason = "Validation G0-G3 全部 PASS，执行一次性 OOS 评价"
    else:
        oos_reason = "Validation 未同时满足 G0/G1/G2/G3 全部 PASS，按预注册继续条件跳过 OOS 预测指标"

    labels_after = snapshot_parent_labels()
    forward_after = snapshot_forward()
    g4_checks = {
        "interpretation_frozen_before_fit": INTERP.exists(),
        "maps_saved": (OUT / "models" / "baseline_maps.json").exists(),
        "bootstrap_records_saved": (OUT / "bootstrap" / "valid_h21_replicates.json").exists(),
        "parent_labels_untouched": labels_before == labels_after,
        "forward_untouched": forward_before == forward_after and len(forward_before) > 0,
        "no_oos_metrics_unless_allowed": oos_continue or not (OUT / "metrics" / "oos_metrics.json").exists(),
        "h21_valid_n": metrics_all["21"]["valid"]["b0"]["n"] == 464,
    }
    g4 = "PASS" if all(g4_checks.values()) else "FAIL"
    verdict = overall_verdict(g0_status, g1, g2, g3, g4)
    further = False  # 无增量挑战者且 G2 未过，不具备进入交易/组合阶段的条件

    gates = {
        "G0": g0_status,
        "G1": g1,
        "G1_B1": g1_b1,
        "G1_B2": g1_b2,
        "G2": g2,
        "G2_reason": g2_reason,
        "G3": g3,
        "G3_B1": g3_b1,
        "G3_B2": g3_b2,
        "G4": g4,
        "G4_checks": g4_checks,
    }
    sample_counts = {
        str(h): {
            period: {
                "n_labeled_kept": metrics_all[str(h)][period]["b0"]["n"] if period != "oos" else g0["horizons"][str(h)]["periods"]["oos"]["n_labeled_kept"]
            }
            for period in ("train", "valid", "oos")
        }
        for h in H_GRID
    }
    payload = {
        "package": PACKAGE,
        "authorization": "AUTHORIZED_PHASE1A_ONLY",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "verdict": verdict,
        "gates": gates,
        "g2_reason": g2_reason,
        "metrics": metrics_all,
        "yearly": yearly_all,
        "bootstrap_valid": {h: {k: v for k, v in boot_summary[h].items() if k != "replicates"} for h in boot_summary},
        "sample_counts": sample_counts,
        "oos_evaluated": bool(oos_continue),
        "oos_reason": oos_reason,
        "oos_metrics": oos_metrics,
        "further_research_eligible": further,
        "paper": False,
        "live": False,
        "phase1d_authorized": False,
        "forward_untouched": g4_checks["forward_untouched"],
        "parent_labels_untouched": g4_checks["parent_labels_untouched"],
        "deviations": [
            "本次授权仅 B0/B1/B2，G2 无挑战者，按预注册记 FAIL",
        ],
    }
    _write_json(OUT / "gates" / "g1_g3_detail.json", gates)
    _write_json(OUT / "gate.json", {
        "package": PACKAGE,
        "project": PROJECT,
        "authorization": "AUTHORIZED_PHASE1A_ONLY",
        "verdict": verdict,
        "G0": g0_status,
        "G1": g1,
        "G2": g2,
        "G3": g3,
        "G4": g4,
        "G1_B1": g1_b1["status"],
        "G1_B2": g1_b2["status"],
        "G3_B1": g3_b1["status"],
        "G3_B2": g3_b2["status"],
        "g2_reason": g2_reason,
        "oos_evaluated": bool(oos_continue),
        "phase1a_execution_authorized": True,
        "phase1d_execution_authorized": False,
        "additional_ml_training_authorized": False,
        "paper": False,
        "live": False,
        "forward_untouched": g4_checks["forward_untouched"],
        "parent_labels_untouched": g4_checks["parent_labels_untouched"],
        "h21_valid_n": metrics_all["21"]["valid"]["b0"]["n"],
        "h21_valid_b0_logloss": metrics_all["21"]["valid"]["b0"]["logloss"],
        "h21_valid_b1_logloss": metrics_all["21"]["valid"]["b1"]["logloss"],
        "h21_valid_b2_logloss": metrics_all["21"]["valid"]["b2"]["logloss"],
        "further_research_eligible": further,
    })
    _write_json(OUT / "audits" / "execution_summary.json", payload)
    write_report(payload)
    print(json.dumps({
        "verdict": verdict,
        "G0": g0_status,
        "G1": g1,
        "G2": g2,
        "G3": g3,
        "G4": g4,
        "oos_evaluated": bool(oos_continue),
        "h21_valid": {
            "b0": metrics_all["21"]["valid"]["b0"]["logloss"],
            "b1": metrics_all["21"]["valid"]["b1"]["logloss"],
            "b2": metrics_all["21"]["valid"]["b2"]["logloss"],
        },
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
