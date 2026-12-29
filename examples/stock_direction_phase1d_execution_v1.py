#!/usr/bin/env python3
"""Stock_Direction_Phase1D_Execution_v1

仅执行已授权的 Phase 1D：D1 绝对方向与 D2 相对方向分别拟合 B0-B3、评价与 Bootstrap。
不训练额外模型，不重跑 1A/Phase 0，不改标签/门槛/Forward。
Paper=NO，Live=NO。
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

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_EXAMPLES.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402

PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
PACKAGE = "Stock_Direction_Phase1D_Execution_v1"
ROOT = _QLIB_EXAMPLES / "factor_lab_output" / PROJECT
OUT = ROOT / PACKAGE
PARENT_LABELS = ROOT / "Direction_Label_And_Data_Qualification_v1" / "labels"
INTERP = OUT / "protocols" / "Phase1D_BaselineOnly_Gate_Interpretation_v1.md"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
CAL_PATH = QLIB_DATA / "calendars" / "day.txt"
BENCH = "SH000300"

H_GRID = (1, 5, 10, 21, 42, 63)
TASKS = {
    "D1": {
        "label_suffix": "abs_label",
        "classes": ("STOCK_UP", "STOCK_DOWN", "STOCK_FLAT"),
    },
    "D2": {
        "label_suffix": "rel_label",
        "classes": ("RELATIVE_UP", "RELATIVE_DOWN", "RELATIVE_FLAT"),
    },
}
TRAIN_START, TRAIN_END = "2017-01-03", "2020-12-31"
VALID_START, VALID_END = "2021-01-04", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-17"
N_BOOT = 1000
SEED = 21
EPS = 1e-15
MIN_GROUP = 200
MIN_DAY_CS = 50
ECE_MAX = 0.10
YEAR_MIN_N = 10000
VALID_MIN_N = 20000
EXPECTED_H21_VALID = 138911
MODELS = ("b0", "b1", "b2", "b3")


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON，NaN 写成 null。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _clean(o: Any) -> Any:
        if isinstance(o, dict):
            return {k: _clean(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_clean(v) for v in o]
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating, float)):
            v = float(o)
            return None if (not np.isfinite(v)) else v
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return o

    path.write_text(json.dumps(_clean(obj), indent=2, ensure_ascii=False), encoding="utf-8")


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


def protect_prob(p: np.ndarray) -> np.ndarray:
    """评价前统一概率保护并重新归一。"""
    q = np.maximum(np.asarray(p, dtype=float), EPS)
    s = q.sum(axis=-1, keepdims=True)
    return q / s


def laplace_probs(y: np.ndarray, k: int = 3) -> np.ndarray:
    """三类 Laplace 平滑。"""
    counts = np.ones(k, dtype=float)
    for i in range(k):
        counts[i] += float((y == i).sum())
    return counts / (float(len(y)) + k)


def logloss_arr(y: np.ndarray, p: np.ndarray) -> float:
    """自然对数 Log Loss。"""
    pp = protect_prob(p)
    return float(-np.mean(np.log(pp[np.arange(len(y)), y])))


def brier_arr(y: np.ndarray, p: np.ndarray) -> float:
    """多分类 Brier。"""
    pp = protect_prob(p)
    oh = np.zeros_like(pp)
    oh[np.arange(len(y)), y] = 1.0
    return float(np.mean(np.sum((pp - oh) ** 2, axis=1)))


def ece_arr(y: np.ndarray, p: np.ndarray) -> float:
    """最大类置信度、10 等宽箱 ECE。"""
    pp = protect_prob(p)
    conf = pp.max(axis=1)
    pred = pp.argmax(axis=1)
    acc = (pred == y).astype(float)
    n = len(y)
    total = 0.0
    for b in range(10):
        lo, hi = b / 10.0, (b + 1) / 10.0
        mask = (conf >= lo) & (conf < hi) if b < 9 else (conf >= lo) & (conf <= hi)
        nb = int(mask.sum())
        if nb:
            total += (nb / n) * abs(float(acc[mask].mean()) - float(conf[mask].mean()))
    return float(total)


def metric_arr(y: np.ndarray, p: np.ndarray) -> Dict[str, float]:
    """主指标。"""
    return {"n": int(len(y)), "logloss": logloss_arr(y, p), "brier": brier_arr(y, p), "ece": ece_arr(y, p)}


def day_equal_metric(dates: np.ndarray, y: np.ndarray, p: np.ndarray) -> Dict[str, float]:
    """按日等权：先日内平均再跨日平均。"""
    order = np.argsort(dates, kind="mergesort")
    dates, y, p = dates[order], y[order], p[order]
    vals = {"logloss": [], "brier": [], "ece": []}
    start = 0
    n = len(y)
    while start < n:
        end = start + 1
        while end < n and dates[end] == dates[start]:
            end += 1
        m = metric_arr(y[start:end], p[start:end])
        for k in vals:
            vals[k].append(m[k])
        start = end
    return {k: float(np.mean(v)) if v else None for k, v in vals.items()} | {"n_days": int(len(vals["logloss"]))}


def circular_block_indices(n: int, block_len: int, rng: np.random.Generator) -> Tuple[np.ndarray, List[int]]:
    """固定长度 circular block bootstrap。"""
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


def load_prices(instruments: Sequence[str], cal: List[str]) -> Tuple[pd.DataFrame, pd.Series]:
    """读取个股与 CSI300 收盘价，保留 Trend_21 预热。"""
    qb.init_qlib(str(QLIB_DATA))
    from qlib.data import D

    start = "2016-01-01"
    qlib_ids = [x.lower() for x in instruments]
    raw = D.features(qlib_ids, ["$close"], start_time=start, end_time=OOS_END, freq="day")
    close = raw["$close"].unstack(level=0)
    close.columns = [str(c).upper() for c in close.columns]
    close.index = pd.DatetimeIndex(close.index).strftime("%Y-%m-%d")
    close = close.reindex(cal)
    mkt = D.features([BENCH], ["$close"], start_time=start, end_time=OOS_END, freq="day")
    mclose = mkt.droplevel(0)["$close"].copy()
    mclose.index = pd.DatetimeIndex(mclose.index).strftime("%Y-%m-%d")
    return close, mclose.reindex(cal)


def trend_21_series(close: pd.Series) -> pd.Series:
    """Trend_21 = Close_t / Close_{t-21} - 1。"""
    c = close.astype(float)
    return c / c.shift(21) - 1.0


def assign_b3_groups(panel: pd.DataFrame) -> pd.Series:
    """按日对有效 Trend_21 做确定性五分位；当日有效数<50 则回退。"""
    out = pd.Series("FALLBACK", index=panel.index, dtype=object)
    for _, idx in panel.groupby("signal_date").groups.items():
        sub = panel.loc[idx]
        ok = sub["trend_21"].notna()
        n = int(ok.sum())
        if n < MIN_DAY_CS:
            continue
        ranks = sub.loc[ok, "trend_21"].rank(method="first")
        q = np.floor((ranks - 1.0) * 5.0 / n).astype(int) + 1
        q = q.clip(1, 5)
        out.loc[ranks.index] = ["Q%d" % int(v) for v in q]
    return out


def period_mask(dates: pd.Series, period: str) -> pd.Series:
    """冻结分期掩码。"""
    if period == "train":
        return (dates >= TRAIN_START) & (dates <= TRAIN_END)
    if period == "valid":
        return (dates >= VALID_START) & (dates <= VALID_END)
    return (dates >= OOS_START) & (dates <= OOS_END)


def next_start(period: str) -> Optional[str]:
    """下一期起始日。"""
    return {"train": VALID_START, "valid": OOS_START, "oos": None}[period]


def build_eval_frame(labels: pd.DataFrame, feat: pd.DataFrame, h: int, task: str, period: str) -> pd.DataFrame:
    """构造评价样本：先 purge，再保留该任务已标注行。"""
    lab_col = f"h{h}_{TASKS[task]['label_suffix']}"
    avail = f"h{h}_label_available_date"
    sub = labels.loc[period_mask(labels["signal_date"], period)].copy()
    nxt = next_start(period)
    if nxt is not None:
        avail_s = sub[avail].astype(str)
        cross = sub[avail].isna() | (avail_s >= nxt) | (avail_s == "None") | (avail_s == "nan")
        sub = sub.loc[~cross]
    sub = sub[sub[lab_col].notna()].copy()
    sub = sub.merge(feat, on=["signal_date", "instrument"], how="left")
    class_index = {c: i for i, c in enumerate(TASKS[task]["classes"])}
    sub["y"] = sub[lab_col].map(class_index)
    sub = sub[sub["y"].notna()].copy()
    sub["y"] = sub["y"].astype(int)
    return sub.sort_values(["signal_date", "instrument"]).reset_index(drop=True)


def fit_task(train: pd.DataFrame) -> Dict[str, Any]:
    """只在 Train 上拟合一条任务的 B0-B3。"""
    y = train["y"].to_numpy()
    b0 = laplace_probs(y)
    maps: Dict[str, Any] = {"b0": {"n": int(len(train)), "probs": b0.tolist()}}
    for kind, col in (("b1", "b1_group"), ("b2", "b2_group"), ("b3", "b3_group")):
        table = {}
        for g, sub in train.groupby(col):
            labs = sub["y"].to_numpy()
            fallback = (len(labs) < MIN_GROUP and kind in {"b1", "b2"}) or str(g) in {"FALLBACK", "FLAT_MOM", "MKT_FLAT"}
            # B3 仅在 FALLBACK 组回退；五分位本身按冻结规则使用组内频率
            if kind == "b3":
                fallback = str(g) == "FALLBACK" or len(labs) == 0
            table[str(g)] = {
                "n": int(len(labs)),
                "fallback_b0": bool(fallback),
                "probs": (b0 if fallback else laplace_probs(labs)).tolist(),
            }
        maps[kind] = table
    return maps


def apply_maps(df: pd.DataFrame, maps: Dict[str, Any]) -> Dict[str, np.ndarray]:
    """把冻结映射应用到样本。"""
    b0 = np.asarray(maps["b0"]["probs"], dtype=float)
    out = {"b0": np.repeat(b0.reshape(1, 3), len(df), axis=0)}
    for kind, col in (("b1", "b1_group"), ("b2", "b2_group"), ("b3", "b3_group")):
        arr = np.zeros((len(df), 3), dtype=float)
        groups = df[col].astype(str).to_numpy()
        table = maps[kind]
        for i, g in enumerate(groups):
            rec = table.get(g)
            arr[i] = b0 if rec is None else np.asarray(rec["probs"], dtype=float)
        out[kind] = arr
    return out


def g0_audit(labels: pd.DataFrame, feat: pd.DataFrame) -> Dict[str, Any]:
    """G0：只读核验 PIT 标签、样本数、Purging 与特征缺失。"""
    out: Dict[str, Any] = {"n_rows": int(len(labels)), "tasks": {}, "feature": {}}
    out["feature"] = {
        "n_feat_rows": int(len(feat)),
        "trend_missing": int(feat["trend_21"].isna().sum()),
        "mkt_trend_missing_days": int(feat.groupby("signal_date")["mkt_trend_21"].first().isna().sum()),
    }
    mismatch = False
    for task in ("D1", "D2"):
        rec = {"horizons": {}}
        for h in H_GRID:
            rec["horizons"][str(h)] = {}
            for period in ("train", "valid", "oos"):
                frame = build_eval_frame(labels, feat, h, task, period)
                rec["horizons"][str(h)][period] = {
                    "n": int(len(frame)),
                    "n_days": int(frame["signal_date"].nunique()) if len(frame) else 0,
                    "n_instruments": int(frame["instrument"].nunique()) if len(frame) else 0,
                    "class_counts": {
                        TASKS[task]["classes"][i]: int((frame["y"] == i).sum()) for i in range(3)
                    }
                    if len(frame)
                    else {},
                }
        rec["h21_valid_n"] = rec["horizons"]["21"]["valid"]["n"]
        rec["h21_valid_match_expected"] = rec["h21_valid_n"] == EXPECTED_H21_VALID
        if not rec["h21_valid_match_expected"]:
            mismatch = True
        rec["h21_valid_ge_20000"] = rec["h21_valid_n"] >= VALID_MIN_N
        out["tasks"][task] = rec
    checks = {
        "label_rows_717992": out["n_rows"] == 717992,
        "d1_h21_valid_138911": out["tasks"]["D1"]["h21_valid_match_expected"],
        "d2_h21_valid_138911": out["tasks"]["D2"]["h21_valid_match_expected"],
        "d1_valid_ge_20000": out["tasks"]["D1"]["h21_valid_ge_20000"],
        "d2_valid_ge_20000": out["tasks"]["D2"]["h21_valid_ge_20000"],
    }
    out["checks"] = checks
    out["sample_mismatch"] = mismatch
    out["status"] = "PASS" if all(checks.values()) else "FAIL"
    return out


def run_bootstrap_panel(df: pd.DataFrame, preds: Dict[str, np.ndarray], h: int, tag: str) -> Dict[str, Any]:
    """按交易日 circular block bootstrap，保留当日全部股票。"""
    dates = df["signal_date"].astype(str).to_numpy()
    y = df["y"].to_numpy()
    uniq = pd.Index(df["signal_date"].astype(str)).unique().tolist()
    day_rows = {d: np.flatnonzero(dates == d) for d in uniq}
    n_days = len(uniq)
    rng = np.random.Generator(np.random.PCG64(SEED))
    store = {f"{m}_{k}": [] for m in ("logloss", "brier", "ece") for k in MODELS}
    pairs = [("b1", "b0"), ("b2", "b0"), ("b3", "b0"), ("b3", "b1"), ("b3", "b2"), ("b2", "b1")]
    deltas = {f"{a}_minus_{b}_{m}": [] for a, b in pairs for m in ("logloss", "brier")}
    recs = []
    for b in range(N_BOOT):
        idx_days, starts = circular_block_indices(n_days, h, rng)
        rows = np.concatenate([day_rows[uniq[i]] for i in idx_days])
        yb = y[rows]
        mb = {k: metric_arr(yb, preds[k][rows]) for k in MODELS}
        for k in MODELS:
            store[f"logloss_{k}"].append(mb[k]["logloss"])
            store[f"brier_{k}"].append(mb[k]["brier"])
            store[f"ece_{k}"].append(mb[k]["ece"])
        for a, c in pairs:
            deltas[f"{a}_minus_{c}_logloss"].append(mb[a]["logloss"] - mb[c]["logloss"])
            deltas[f"{a}_minus_{c}_brier"].append(mb[a]["brier"] - mb[c]["brier"])
        recs.append(
            {
                "replicate_id": b,
                "pair_id": f"{tag}_H{h}_B{b}",
                "block_starts": starts,
                "sampled_dates": [uniq[i] for i in idx_days],
                "n_effective": int(len(rows)),
            }
        )
    return {
        "tag": tag,
        "horizon": h,
        "block_length": h,
        "n_days": n_days,
        "n_rows": int(len(df)),
        "n_bootstrap": N_BOOT,
        "seed": SEED,
        "rng": "numpy.random.Generator(numpy.random.PCG64)",
        "numpy_version": np.__version__,
        "metric_ci": {k: percentile_ci(np.asarray(v, dtype=float)) for k, v in store.items()},
        "delta_ci": {k: percentile_ci(np.asarray(v, dtype=float)) for k, v in deltas.items()},
        "replicates": recs,
    }


def judge_vs(point: Dict[str, Any], boot: Dict[str, Any], challenger: str, baseline: str) -> Dict[str, Any]:
    """判定 challenger 相对 baseline 的冻结改善规则。"""
    ch, bl = point[challenger], point[baseline]
    d_ll = boot["delta_ci"][f"{challenger}_minus_{baseline}_logloss"]
    d_br = boot["delta_ci"][f"{challenger}_minus_{baseline}_brier"]
    point_better = (ch["logloss"] < bl["logloss"]) and (ch["brier"] < bl["brier"])
    ece_ok = ch["ece"] <= ECE_MAX
    ci_ok = (d_ll["p975"] < 0) and (d_br["p975"] < 0)
    if baseline == "b0":
        if point_better and ece_ok and ci_ok:
            status = "PASS"
        elif point_better:
            status = "CONDITIONAL"
        else:
            status = "FAIL"
    else:
        status = "PASS" if (point_better and ci_ok) else ("CONDITIONAL" if point_better else "FAIL")
    return {
        "status": status,
        "point_better": point_better,
        "ece_ok": ece_ok,
        "ci_ok": ci_ok,
        "delta_logloss_point": ch["logloss"] - bl["logloss"],
        "delta_brier_point": ch["brier"] - bl["brier"],
        "delta_logloss_ci": d_ll,
        "delta_brier_ci": d_br,
        "challenger": {k: ch[k] for k in ("logloss", "brier", "ece", "n")},
        "baseline": {k: bl[k] for k in ("logloss", "brier", "ece", "n")},
    }


def judge_g3(yearly: Dict[str, Any], challenger: str) -> Dict[str, Any]:
    """G3：年度 Log Loss 相对固定 Train-B0。"""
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
        n_better += int(better)
        worse_cap = worse_cap or (not cap_ok)
        years[year] = {
            "n": rec["n"],
            "challenger_logloss": ll_c,
            "train_b0_logloss": ll_b0,
            "better_than_b0": better,
            "within_1_05_b0": cap_ok,
        }
    status = "FAIL" if (insufficient or worse_cap or n_better < 1) else "PASS"
    return {"status": status, "years": years, "n_years_better": n_better}


def line_g1(g1s: Dict[str, Dict[str, Any]]) -> str:
    """线级 G1。"""
    if any(v["status"] == "PASS" for v in g1s.values()):
        return "PASS"
    if any(v["point_better"] for v in g1s.values()):
        return "CONDITIONAL"
    return "FAIL"


def line_g3(g3s: Dict[str, Dict[str, Any]]) -> str:
    """线级 G3，区分模型差异。"""
    flags = [v["status"] == "PASS" for v in g3s.values()]
    if all(flags):
        return "PASS"
    if any(flags):
        return "PASS_WITH_MODEL_DIFFERENCES"
    return "FAIL"


def overall_verdict(g0: str, g1: str, g2: str, g3: str, g4: str) -> str:
    """总 Gate。G3 的 PASS_WITH_MODEL_DIFFERENCES 不算全部通过。"""
    if g0 != "PASS" or g4 != "PASS" or g1 == "FAIL":
        return "FAIL"
    if g1 == "PASS" and g2 == "PASS" and g3 == "PASS" and g4 == "PASS":
        return "PASS"
    return "CONDITIONAL"


def main() -> None:
    """执行 Phase 1D。"""
    if not INTERP.exists():
        raise RuntimeError("missing pre-registered gate interpretation")
    for sub in ("audits", "metrics", "bootstrap", "models", "predictions", "gates"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)

    forward_before = snapshot_forward()
    labels_before = snapshot_parent_labels()
    cal = load_calendar()
    labels = pd.read_parquet(PARENT_LABELS / "stock_direction_labels.parquet")
    labels["signal_date"] = labels["signal_date"].astype(str)
    labels["instrument"] = labels["instrument"].astype(str)
    instruments = sorted(labels["instrument"].unique())
    close, mclose = load_prices(instruments, cal)
    mtrend = trend_21_series(mclose)

    # 特征面板：仅标签表中的 PIT 有效 T 收盘行
    feat = labels[["signal_date", "instrument"]].copy()
    trend_map = close.apply(trend_21_series, axis=0)
    stacked = trend_map.stack(dropna=False).rename("trend_21").reset_index()
    stacked.columns = ["signal_date", "instrument", "trend_21"]
    feat = feat.merge(stacked, on=["signal_date", "instrument"], how="left")
    feat["mkt_trend_21"] = feat["signal_date"].map(mtrend.to_dict())
    b1 = np.full(len(feat), "FLAT_MOM", dtype=object)
    tr = feat["trend_21"].to_numpy()
    b1[np.isfinite(tr) & (tr > 0)] = "UP_MOM"
    b1[np.isfinite(tr) & (tr < 0)] = "DOWN_MOM"
    feat["b1_group"] = b1
    b2 = np.full(len(feat), "MKT_FLAT", dtype=object)
    mt = feat["mkt_trend_21"].to_numpy()
    b2[np.isfinite(mt) & (mt > 0)] = "MKT_UP"
    b2[np.isfinite(mt) & (mt < 0)] = "MKT_DOWN"
    feat["b2_group"] = b2
    feat["b3_group"] = assign_b3_groups(feat)

    g0 = g0_audit(labels, feat)
    _write_json(OUT / "audits" / "g0_audit.json", g0)
    if g0["sample_mismatch"]:
        # 样本数与先前核对不一致时先落盘，不静默继续主评价
        _write_json(OUT / "gate.json", {
            "package": PACKAGE,
            "verdict": "FAIL",
            "reason": "H21_VALID_SAMPLE_MISMATCH",
            "g0": g0["tasks"],
        })
        print(json.dumps({"verdict": "FAIL", "reason": "H21_VALID_SAMPLE_MISMATCH"}, ensure_ascii=False))
        return

    results: Dict[str, Any] = {}
    for task in ("D1", "D2"):
        task_res: Dict[str, Any] = {"metrics": {}, "yearly": {}, "maps": {}, "g1": {}, "g3": {}, "pairs": {}}
        for h in H_GRID:
            train = build_eval_frame(labels, feat, h, task, "train")
            valid = build_eval_frame(labels, feat, h, task, "valid")
            maps = fit_task(train)
            task_res["maps"][str(h)] = maps
            task_res["metrics"][str(h)] = {}
            task_res["yearly"][str(h)] = {"valid": {}}
            for period, frame in (("train", train), ("valid", valid)):
                preds = apply_maps(frame, maps)
                point = {k: metric_arr(frame["y"].to_numpy(), preds[k]) for k in MODELS}
                dayeq = {
                    k: day_equal_metric(frame["signal_date"].astype(str).to_numpy(), frame["y"].to_numpy(), preds[k])
                    for k in MODELS
                }
                task_res["metrics"][str(h)][period] = {"stock_day": point, "day_equal": dayeq}
                if period == "valid":
                    tmp = frame.copy()
                    tmp["year"] = tmp["signal_date"].str[:4]
                    for year, g in tmp.groupby("year"):
                        yp = apply_maps(g, maps)
                        task_res["yearly"][str(h)]["valid"][str(year)] = {
                            "n": int(len(g)),
                            **{k: metric_arr(g["y"].to_numpy(), yp[k]) for k in MODELS},
                        }
            valid_preds = apply_maps(valid, maps)
            boot = run_bootstrap_panel(valid, valid_preds, h, f"{task}_valid")
            reps = boot.pop("replicates")
            _write_json(OUT / "bootstrap" / f"{task}_valid_h{h}_replicates.json", {
                "task": task,
                "horizon": h,
                "n_replicates": len(reps),
                "rng": boot["rng"],
                "numpy_version": boot["numpy_version"],
                "seed": SEED,
                "block_length": h,
                "replicates": reps,
            })
            task_res.setdefault("bootstrap", {})[str(h)] = boot
            # 保存 H=21 预测以便复现
            if h == 21:
                pred_df = valid[["signal_date", "instrument", "y"]].copy()
                for k in MODELS:
                    pred_df[f"{k}_p0"] = valid_preds[k][:, 0]
                    pred_df[f"{k}_p1"] = valid_preds[k][:, 1]
                    pred_df[f"{k}_p2"] = valid_preds[k][:, 2]
                pred_df.to_parquet(OUT / "predictions" / f"{task}_valid_h21.parquet", index=False)

        h21_point = task_res["metrics"]["21"]["valid"]["stock_day"]
        h21_boot = task_res["bootstrap"]["21"]
        g1s = {m: judge_vs(h21_point, h21_boot, m, "b0") for m in ("b1", "b2", "b3")}
        pairs = {
            "b3_vs_b1": judge_vs(h21_point, h21_boot, "b3", "b1"),
            "b3_vs_b2": judge_vs(h21_point, h21_boot, "b3", "b2"),
            "b2_vs_b1": judge_vs(h21_point, h21_boot, "b2", "b1"),
        }
        g3s = {m: judge_g3(task_res["yearly"]["21"]["valid"], m) for m in ("b1", "b2", "b3")}
        g1 = line_g1(g1s)
        g2 = "FAIL"
        g3 = line_g3(g3s)
        task_res["g1"] = g1s
        task_res["g3"] = g3s
        task_res["pairs"] = pairs
        task_res["line"] = {"G1": g1, "G2": g2, "G3": g3, "G2_reason": "NO_DEMONSTRATED_INCREMENTAL_VALUE"}
        results[task] = task_res

    labels_after = snapshot_parent_labels()
    forward_after = snapshot_forward()
    g4_checks = {
        "interpretation_frozen_before_fit": INTERP.exists(),
        "parent_labels_untouched": labels_before == labels_after,
        "forward_untouched": forward_before == forward_after and len(forward_before) > 0,
        "d1_boot_saved": (OUT / "bootstrap" / "D1_valid_h21_replicates.json").exists(),
        "d2_boot_saved": (OUT / "bootstrap" / "D2_valid_h21_replicates.json").exists(),
        "no_oos_metrics": not (OUT / "metrics" / "oos_metrics.json").exists(),
    }
    g4 = "PASS" if all(g4_checks.values()) else "FAIL"

    gate = {
        "package": PACKAGE,
        "authorization": "AUTHORIZED_PHASE1D_ONLY",
        "paper": False,
        "live": False,
        "forward_untouched": g4_checks["forward_untouched"],
        "parent_labels_untouched": g4_checks["parent_labels_untouched"],
        "phase1a_rerun": False,
        "additional_ml_training_authorized": False,
        "G0": g0["status"],
        "G4": g4,
        "G4_checks": g4_checks,
        "tasks": {},
    }
    lines = [
        f"# {PACKAGE}",
        "",
        f"- 授权：AUTHORIZED_PHASE1D_ONLY",
        f"- G0={g0['status']}；G4={g4}",
        f"- Paper=NO；Live=NO；Forward 未改：{g4_checks['forward_untouched']}",
        "- D1 与 D2 独立判定，不合并总 PASS",
        "- 未训练额外模型；未重跑 1A",
        "",
    ]
    for task in ("D1", "D2"):
        line = results[task]["line"]
        oos_ok = g0["status"] == "PASS" and line["G1"] == "PASS" and line["G2"] == "PASS" and line["G3"] == "PASS"
        verdict = overall_verdict(g0["status"], line["G1"], line["G2"], line["G3"], g4)
        h21 = results[task]["metrics"]["21"]["valid"]["stock_day"]
        gate["tasks"][task] = {
            "verdict": verdict,
            "G1": line["G1"],
            "G2": line["G2"],
            "G3": line["G3"],
            "G2_reason": line["G2_reason"],
            "oos_evaluated": False if not oos_ok else True,
            "h21_valid_n": h21["b0"]["n"],
            "h21_metrics": h21,
            "G1_detail": {k: v["status"] for k, v in results[task]["g1"].items()},
            "G3_detail": {k: v["status"] for k, v in results[task]["g3"].items()},
        }
        # 本轮 G2 结构性 FAIL，强制不跑 OOS
        gate["tasks"][task]["oos_evaluated"] = False
        gate["tasks"][task]["oos_reason"] = "Validation 未同时满足 G0/G1/G2/G3 全部 PASS"
        lines += [
            f"## {task}",
            "",
            f"- 线级：**{verdict}**；G1={line['G1']} G2={line['G2']} G3={line['G3']}",
            f"- H=21 Validation n={h21['b0']['n']}",
            f"- B0 LL={h21['b0']['logloss']:.6f} Brier={h21['b0']['brier']:.6f} ECE={h21['b0']['ece']:.6f}",
            f"- B1 LL={h21['b1']['logloss']:.6f} Brier={h21['b1']['brier']:.6f} ECE={h21['b1']['ece']:.6f}",
            f"- B2 LL={h21['b2']['logloss']:.6f} Brier={h21['b2']['brier']:.6f} ECE={h21['b2']['ece']:.6f}",
            f"- B3 LL={h21['b3']['logloss']:.6f} Brier={h21['b3']['brier']:.6f} ECE={h21['b3']['ece']:.6f}",
            f"- OOS 未执行",
            "",
        ]
    # 去掉 replicates 后落盘摘要
    summary = {
        "g0": g0,
        "results": {
            task: {
                "maps": results[task]["maps"],
                "metrics": results[task]["metrics"],
                "yearly": results[task]["yearly"],
                "bootstrap": results[task]["bootstrap"],
                "g1": results[task]["g1"],
                "g3": results[task]["g3"],
                "pairs": results[task]["pairs"],
                "line": results[task]["line"],
            }
            for task in results
        },
        "gate": gate,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(OUT / "models" / "baseline_maps.json", {t: results[t]["maps"] for t in results})
    _write_json(OUT / "metrics" / "period_metrics.json", {t: results[t]["metrics"] for t in results})
    _write_json(OUT / "metrics" / "yearly_metrics.json", {t: results[t]["yearly"] for t in results})
    _write_json(OUT / "metrics" / "bootstrap_valid_summary.json", {t: results[t]["bootstrap"] for t in results})
    _write_json(OUT / "gates" / "g1_g3_detail.json", {t: {"g1": results[t]["g1"], "g3": results[t]["g3"], "pairs": results[t]["pairs"], "line": results[t]["line"]} for t in results})
    _write_json(OUT / "gate.json", gate)
    _write_json(OUT / "audits" / "execution_summary.json", summary)
    lines.append("预测能力成立不代表可交易 Alpha。")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "G0": g0["status"],
        "D1": gate["tasks"]["D1"]["verdict"],
        "D2": gate["tasks"]["D2"]["verdict"],
        "D1_G1": gate["tasks"]["D1"]["G1"],
        "D2_G1": gate["tasks"]["D2"]["G1"],
        "D1_n": gate["tasks"]["D1"]["h21_valid_n"],
        "D2_n": gate["tasks"]["D2"]["h21_valid_n"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
