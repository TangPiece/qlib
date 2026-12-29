#!/usr/bin/env python3
"""T1 市场级方向/拐点基准包。

按规划规格构造指数+全A广度面板，训练方向/拐点分类器，
并输出 market_panel / predictions / metrics / qa。
Paper=NO，Live=NO。不改任何 Forward 日志。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

# ---------------------------------------------------------------------------
# 冻结规格（来自规划；未写明处用可复现默认，并写入 QA）
# ---------------------------------------------------------------------------
QLIB_DIR = Path("/Users/900game/.qlib/qlib_data/cn_data")
PARQUET_DAILY = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/daily")
SEC_MASTER = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/security/security_master.parquet")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Market_Direction_Turn_T1_v1")

INDEX_PRIMARY = "SH000300"
INDEX_ROBUST = "SH000985"
INDEX_CODES = (INDEX_PRIMARY, INDEX_ROBUST)

PANEL_START = "2005-01-04"
PANEL_END = "2026-11-12"  # 旁路日线末日；广度特征截止日
LOAD_START = "2004-01-02"  # 给 MA60 / ret60 留预热
HORIZON = 20
LISTED_MIN_DAYS = 60
TURN_TH = 0.02
# 规格只写「广度>阈值」，未给数字；顶部 0.70 / 底部 0.30 作为执行默认
RULE_BREADTH_HIGH = 0.70
RULE_BREADTH_LOW = 0.30

TRAIN_START, TRAIN_END = "2005-01-04", "2014-12-31"
VALID_START, VALID_END = "2015-01-05", "2016-12-30"
OOS_START, OOS_END = "2017-01-03", "2024-12-31"
HOLD_START = "2025-01-02"

DIR_TARGETS = ("label_dir5", "label_dir20")
TURN_TARGETS = ("label_turn_top20", "label_turn_bottom20")
ALL_TARGETS = DIR_TARGETS + TURN_TARGETS

FEATURE_FULL = [
    "ret1",
    "ret5",
    "ret20",
    "ret60",
    "vol20",
    "vol60",
    "ma20_gap",
    "ma60_gap",
    "volume_ratio",
    "breadth_ma20",
    "breadth_ma60",
    "adv_dec_20",
    "limit_up_count",
    "limit_down_count",
    "median_turnover_20",
]
FEATURE_3F = ["ret20", "vol20", "breadth_ma20"]


def read_calendar() -> pd.DatetimeIndex:
    """读取 Qlib 交易日历。"""
    days = [x.strip() for x in (QLIB_DIR / "calendars" / "day.txt").read_text().splitlines() if x.strip()]
    return pd.DatetimeIndex(pd.to_datetime(days))


def read_qlib_bin(code: str, field: str, calendar: pd.DatetimeIndex) -> pd.Series:
    """读取单只标的的 Qlib day.bin，对齐到交易日历。"""
    path = QLIB_DIR / "features" / code.lower() / f"{field}.day.bin"
    raw = np.fromfile(path, dtype="<f4")
    if raw.size < 2:
        return pd.Series(dtype=float)
    start = int(raw[0])
    vals = raw[1:].astype(float)
    idx = calendar[start : start + len(vals)]
    s = pd.Series(vals, index=idx, name=field)
    s = s.replace([np.inf, -np.inf], np.nan)
    return s


def load_index_frame(code: str, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """加载指数 OHLCV，并计算只用 <=t 的价量特征。"""
    close = read_qlib_bin(code, "close", calendar)
    volume = read_qlib_bin(code, "volume", calendar)
    df = pd.DataFrame({"close": close, "volume": volume}).sort_index()
    # 缺失收盘价保持 NaN，禁止前向填充，避免把停更指数日当成可交易日
    df.loc[df["close"] <= 0, "close"] = np.nan
    df.loc[df["volume"] <= 0, "volume"] = np.nan
    df["ret1"] = df["close"].pct_change(1, fill_method=None)
    df["ret5"] = df["close"].pct_change(5, fill_method=None)
    df["ret20"] = df["close"].pct_change(20, fill_method=None)
    df["ret60"] = df["close"].pct_change(60, fill_method=None)
    df["vol20"] = df["ret1"].rolling(20, min_periods=20).std()
    df["vol60"] = df["ret1"].rolling(60, min_periods=60).std()
    ma20 = df["close"].rolling(20, min_periods=20).mean()
    ma60 = df["close"].rolling(60, min_periods=60).mean()
    df["ma20_gap"] = df["close"] / ma20 - 1.0
    df["ma60_gap"] = df["close"] / ma60 - 1.0
    vol_ma20 = df["volume"].rolling(20, min_periods=20).mean()
    df["volume_ratio"] = df["volume"] / vol_ma20
    # 方向标签：未来 h 日对数收益符号；特征侧不可见
    df["label_dir5"] = (np.log(df["close"].shift(-5) / df["close"]) > 0).astype(float)
    df["label_dir20"] = (np.log(df["close"].shift(-20) / df["close"]) > 0).astype(float)
    # 等窗反转拐点：过去 20 日与未来 20 日简单收益反向且幅度超过 2%
    past20 = df["close"] / df["close"].shift(20) - 1.0
    fut20 = df["close"].shift(-20) / df["close"] - 1.0
    df["label_turn_top20"] = ((past20 > TURN_TH) & (fut20 < -TURN_TH)).astype(float)
    df["label_turn_bottom20"] = ((past20 < -TURN_TH) & (fut20 > TURN_TH)).astype(float)
    # 当前或未来收盘缺失时标签置空；拐点还要求过去 20 日价格可得
    df.loc[df["close"].isna() | df["close"].shift(-5).isna(), "label_dir5"] = np.nan
    miss20 = df["close"].isna() | df["close"].shift(-20).isna()
    df.loc[miss20, ["label_dir20", "label_turn_top20", "label_turn_bottom20"]] = np.nan
    df.loc[df["close"].shift(20).isna(), ["label_turn_top20", "label_turn_bottom20"]] = np.nan
    return df


def load_stock_daily() -> pd.DataFrame:
    """读取旁路日线必要字段，用于广度/涨跌停/换手。"""
    cols = [
        "qlib_code",
        "日期",
        "收盘价",
        "成交量(股)",
        "换手率(%)",
        "停牌标记",
        "涨跌停状态",
        "复权因子(后)",
    ]
    frames = []
    for year_dir in sorted(PARQUET_DAILY.glob("year=*")):
        year = int(year_dir.name.split("=")[1])
        if year < 2004 or year > 2026:
            continue
        for part in sorted(year_dir.glob("*.parquet")):
            frames.append(pd.read_parquet(part, columns=cols))
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["日期"])
    df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
    df = df[(df["date"] >= LOAD_START) & (df["date"] <= PANEL_END)].copy()
    df["adj_close"] = df["收盘价"].astype(float) * df["复权因子(后)"].astype(float)
    df["volume"] = df["成交量(股)"].astype(float)
    df["turnover"] = df["换手率(%)"].astype(float)
    df["suspend"] = df["停牌标记"].fillna(0).astype(int)
    df["limit_state"] = df["涨跌停状态"].fillna(9).astype(int)
    return df[
        ["qlib_code", "date", "adj_close", "volume", "turnover", "suspend", "limit_state"]
    ]


def eligible_mask(stock: pd.DataFrame, master: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """t 日可交易宇宙：已上市未退市、上市满 60 交易日、未停牌、成交量>0。不做 ST 过滤。"""
    m = master.set_index("qlib_code")
    # 主表存在 2999-12-31 哨兵上市日（状态=未知），按缺失处理，不纳入广度宇宙
    list_date = pd.to_datetime(m["上市日"], errors="coerce")
    list_date = list_date.mask(list_date >= pd.Timestamp("2262-01-01"))
    delist_date = pd.to_datetime(m["退市日"], errors="coerce")
    delist_date = delist_date.mask(delist_date >= pd.Timestamp("2262-01-01"))
    cal_index = {d: i for i, d in enumerate(calendar)}

    ld = stock["qlib_code"].map(list_date)
    dd = stock["qlib_code"].map(delist_date)
    # 主表缺失时，不纳入广度宇宙，避免用未来可见的当前快照硬补
    has_master = stock["qlib_code"].isin(m.index)
    listed_ok = has_master & ld.notna() & (stock["date"] >= ld)
    not_delist = dd.isna() | (stock["date"] <= dd)

    # 上市满 60 个交易日：用日历位置差，上市当日计 0
    date_pos = stock["date"].map(cal_index)
    list_pos = ld.map(lambda x: cal_index.get(pd.Timestamp(x), np.nan) if pd.notna(x) else np.nan)
    seasoned = (date_pos - list_pos) >= LISTED_MIN_DAYS

    tradable = (stock["suspend"] != 1) & (stock["volume"] > 0) & stock["adj_close"].gt(0)
    return listed_ok & not_delist & seasoned & tradable


def build_breadth(stock: pd.DataFrame, calendar: pd.DatetimeIndex) -> tuple[pd.DataFrame, dict]:
    """按日聚合全 A 广度特征。全部只用当日及过去窗口。"""
    stock = stock.sort_values(["qlib_code", "date"]).copy()
    g = stock.groupby("qlib_code", sort=False)
    stock["ma20"] = g["adj_close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    stock["ma60"] = g["adj_close"].transform(lambda s: s.rolling(60, min_periods=60).mean())
    stock["ret20"] = g["adj_close"].transform(lambda s: s.pct_change(20, fill_method=None))
    stock["to20"] = g["turnover"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    stock["above_ma20"] = stock["adj_close"] > stock["ma20"]
    stock["above_ma60"] = stock["adj_close"] > stock["ma60"]

    use = stock[stock["eligible"]].copy()
    rows = []
    for dt, sub in use.groupby("date", sort=True):
        n = len(sub)
        n_ma20 = int(sub["ma20"].notna().sum())
        n_ma60 = int(sub["ma60"].notna().sum())
        n_ret20 = int(sub["ret20"].notna().sum())
        up20 = int((sub["ret20"] > 0).sum())
        dn20 = int((sub["ret20"] < 0).sum())
        rows.append(
            {
                "date": dt,
                "universe_n": n,
                "breadth_ma20": float(sub.loc[sub["ma20"].notna(), "above_ma20"].mean()) if n_ma20 else np.nan,
                "breadth_ma60": float(sub.loc[sub["ma60"].notna(), "above_ma60"].mean()) if n_ma60 else np.nan,
                # 原始上涨/下跌家数比在下跌家数接近 0 时会爆炸；模型使用有界净广度
                "adv_dec_20": ((up20 - dn20) / (up20 + dn20)) if (up20 + dn20) > 0 else np.nan,
                "adv_dec_20_raw_ratio": (up20 / dn20) if dn20 > 0 else np.nan,
                "limit_up_count": int((sub["limit_state"] == 1).sum()),
                "limit_down_count": int((sub["limit_state"] == -1).sum()),
                "median_turnover_20": float(sub["to20"].median()) if sub["to20"].notna().any() else np.nan,
                "n_ma20": n_ma20,
                "n_ma60": n_ma60,
                "n_ret20": n_ret20,
            }
        )
    breadth = pd.DataFrame(rows).sort_values("date")
    qa = {
        "breadth_days": int(len(breadth)),
        "breadth_universe_n_median": float(breadth["universe_n"].median()) if len(breadth) else np.nan,
        "breadth_universe_n_min": int(breadth["universe_n"].min()) if len(breadth) else 0,
        "breadth_universe_n_max": int(breadth["universe_n"].max()) if len(breadth) else 0,
    }
    return breadth, qa


def assign_split(dates: pd.Series, calendar: pd.DatetimeIndex) -> pd.Series:
    """按规划切分，并在 train/valid、valid/oos、oos/holdout 边界前推 20 个交易日做 purge。"""
    cal = list(calendar)
    cal_pos = {d: i for i, d in enumerate(cal)}

    def first_on_or_after(day: str) -> pd.Timestamp:
        ts = pd.Timestamp(day)
        for d in cal:
            if d >= ts:
                return d
        return cal[-1]

    valid_first = first_on_or_after(VALID_START)
    oos_first = first_on_or_after(OOS_START)
    hold_first = first_on_or_after(HOLD_START)

    def purge_start(next_first: pd.Timestamp) -> pd.Timestamp:
        i = cal_pos[next_first]
        j = max(0, i - HORIZON)
        return cal[j]

    train_purge_from = purge_start(valid_first)
    valid_purge_from = purge_start(oos_first)
    oos_purge_from = purge_start(hold_first)

    out = []
    for d in pd.to_datetime(dates):
        if d < pd.Timestamp(TRAIN_START) or d > pd.Timestamp(PANEL_END):
            out.append("out")
        elif pd.Timestamp(TRAIN_START) <= d <= pd.Timestamp(TRAIN_END):
            out.append("purge" if d >= train_purge_from else "train")
        elif pd.Timestamp(VALID_START) <= d <= pd.Timestamp(VALID_END):
            out.append("purge" if d >= valid_purge_from else "valid")
        elif pd.Timestamp(OOS_START) <= d <= pd.Timestamp(OOS_END):
            out.append("purge" if d >= oos_purge_from else "oos")
        elif d >= pd.Timestamp(HOLD_START):
            out.append("holdout")
        else:
            # 切分空隙（如年末非交易日边界）记 purge，避免泄漏到下一段
            out.append("purge")
    return pd.Series(out, index=dates.index)


def safe_auc(y: np.ndarray, p: np.ndarray) -> float:
    if len(np.unique(y)) < 2:
        return np.nan
    return float(roc_auc_score(y, p))


def safe_prauc(y: np.ndarray, p: np.ndarray) -> float:
    if y.sum() == 0:
        return np.nan
    return float(average_precision_score(y, p))


def top10_pr(y: np.ndarray, p: np.ndarray) -> tuple[float, float]:
    """按预测概率取最高 10% 样本，计算 precision / recall。"""
    n = len(y)
    if n == 0:
        return np.nan, np.nan
    k = max(1, int(np.ceil(n * 0.10)))
    idx = np.argsort(-p)[:k]
    hit = y[idx].sum()
    precision = float(hit / k)
    recall = float(hit / y.sum()) if y.sum() > 0 else np.nan
    return precision, recall


def fit_logit(x_train: np.ndarray, y_train: np.ndarray, class_weight=None) -> tuple[StandardScaler, LogisticRegression]:
    """仅用训练集拟合标准化 + 逻辑回归。"""
    scaler = StandardScaler()
    xs = scaler.fit_transform(x_train)
    clf = LogisticRegression(
        max_iter=2000,
        solver="lbfgs",
        class_weight=class_weight,
        random_state=0,
    )
    clf.fit(xs, y_train)
    return scaler, clf


def predict_logit(scaler: StandardScaler, clf: LogisticRegression, x: np.ndarray) -> np.ndarray:
    return clf.predict_proba(scaler.transform(x))[:, 1]


def evaluate_block(y: np.ndarray, p: np.ndarray, thresh: float = 0.5) -> dict:
    """计算单模型单切片指标。"""
    y = y.astype(int)
    p = np.clip(p.astype(float), 1e-6, 1 - 1e-6)
    pred = (p >= thresh).astype(int)
    # 常数概率时 balanced_accuracy 仍可算
    try:
        bacc = float(balanced_accuracy_score(y, pred))
    except Exception:
        bacc = np.nan
    prec10, rec10 = top10_pr(y, p)
    return {
        "n": int(len(y)),
        "pos_rate": float(y.mean()) if len(y) else np.nan,
        "auc": safe_auc(y, p),
        "pr_auc": safe_prauc(y, p),
        "brier": float(brier_score_loss(y, p)) if len(y) else np.nan,
        "balanced_accuracy": bacc,
        "precision_top10": prec10,
        "recall_top10": rec10,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    calendar = read_calendar()
    master = pd.read_parquet(SEC_MASTER)
    master["qlib_code"] = master["qlib_code"].astype(str).str.upper()

    print("load stock daily...")
    stock = load_stock_daily()
    parquet_codes = set(stock["qlib_code"].unique())
    master_codes = set(master["qlib_code"].unique())
    stock["eligible"] = eligible_mask(stock, master, calendar)
    print("eligible rows", int(stock["eligible"].sum()), "/", len(stock))

    print("build breadth...")
    breadth, breadth_qa = build_breadth(stock, calendar)
    breadth = breadth[(breadth["date"] >= PANEL_START) & (breadth["date"] <= PANEL_END)]

    print("build market panel...")
    panels = []
    for code in INDEX_CODES:
        idx = load_index_frame(code, calendar)
        idx = idx[(idx.index >= PANEL_START) & (idx.index <= PANEL_END)].copy()
        idx["date"] = idx.index
        merged = idx.merge(breadth, on="date", how="left")
        merged["index_code"] = code
        merged["split"] = assign_split(merged["date"], calendar)
        panels.append(merged)
    panel = pd.concat(panels, ignore_index=True)

    panel_cols = [
        "date",
        "index_code",
        "split",
        "close",
        "ret1",
        "ret5",
        "ret20",
        "ret60",
        "vol20",
        "vol60",
        "ma20_gap",
        "ma60_gap",
        "breadth_ma20",
        "breadth_ma60",
        "adv_dec_20",
        "limit_up_count",
        "limit_down_count",
        "median_turnover_20",
        "label_dir5",
        "label_dir20",
        "label_turn_top20",
        "label_turn_bottom20",
    ]
    # volume_ratio 参与建模，一并落盘便于复核
    panel_out = panel[panel_cols + ["volume_ratio", "universe_n", "adv_dec_20_raw_ratio"]].copy()
    panel_out.to_parquet(OUT_DIR / "market_panel.parquet", index=False)

    pred_rows = []
    metric_rows = []

    for code in INDEX_CODES:
        sub = panel[panel["index_code"] == code].copy()
        train_mask = (sub["split"] == "train")
        for target in ALL_TARGETS:
            # 训练：标签与对应特征完整
            feat_for_full = FEATURE_FULL
            tr = sub[train_mask & sub[target].notna() & sub[feat_for_full].notna().all(axis=1)]
            if tr.empty or tr[target].nunique() < 2:
                print("skip train", code, target, "n", len(tr))
                continue
            y_tr = tr[target].astype(int).to_numpy()
            pos_rate = float(y_tr.mean())

            scaler_3, clf_3 = fit_logit(tr[FEATURE_3F].to_numpy(), y_tr)
            scaler_f, clf_f = fit_logit(tr[FEATURE_FULL].to_numpy(), y_tr)
            scaler_t, clf_t = fit_logit(tr[FEATURE_FULL].to_numpy(), y_tr, class_weight="balanced")

            for split in ("train", "valid", "oos", "holdout"):
                sl = sub[(sub["split"] == split) & sub[target].notna()].copy()
                if sl.empty:
                    continue

                # 各模型可用样本：该模型所需特征完整
                models_p = {}

                sl_base = sl.copy()
                models_p["prevalence"] = np.full(len(sl_base), pos_rate)
                # 持续性：方向任务用过去 20 日收益符号；拐点任务仍输出该基线便于对照
                pers = np.where(sl_base["ret20"].fillna(0) > 0, 1.0, 0.0)
                models_p["persistence"] = pers

                sl3 = sl_base[sl_base[FEATURE_3F].notna().all(axis=1)]
                slf = sl_base[sl_base[FEATURE_FULL].notna().all(axis=1)]

                p3 = pd.Series(np.nan, index=sl_base.index)
                pf = pd.Series(np.nan, index=sl_base.index)
                pt = pd.Series(np.nan, index=sl_base.index)
                prule = pd.Series(np.nan, index=sl_base.index)
                if len(sl3):
                    p3.loc[sl3.index] = predict_logit(scaler_3, clf_3, sl3[FEATURE_3F].to_numpy())
                if len(slf):
                    pf.loc[slf.index] = predict_logit(scaler_f, clf_f, slf[FEATURE_FULL].to_numpy())
                    pt.loc[slf.index] = predict_logit(scaler_t, clf_t, slf[FEATURE_FULL].to_numpy())
                    if target == "label_turn_top20":
                        prule.loc[slf.index] = (
                            (slf["ret20"] > TURN_TH) & (slf["breadth_ma20"] > RULE_BREADTH_HIGH)
                        ).astype(float)
                    elif target == "label_turn_bottom20":
                        prule.loc[slf.index] = (
                            (slf["ret20"] < -TURN_TH) & (slf["breadth_ma20"] < RULE_BREADTH_LOW)
                        ).astype(float)

                models_p["logit_3f"] = p3.to_numpy()
                models_p["logit_full"] = pf.to_numpy()
                if target in TURN_TARGETS:
                    models_p["logit_turn"] = pt.to_numpy()
                    models_p["rule_overbought"] = prule.to_numpy()

                y_all = sl_base[target].astype(int).to_numpy()
                dates = sl_base["date"].to_numpy()

                split_metrics = {}
                for model, pvec in models_p.items():
                    ok = np.isfinite(pvec)
                    if ok.sum() == 0:
                        continue
                    y = y_all[ok]
                    p = pvec[ok]
                    ev = evaluate_block(y, p)
                    split_metrics[model] = ev
                    for dt, yy, pp in zip(dates[ok], y, p):
                        pred_rows.append(
                            {
                                "date": pd.Timestamp(dt).strftime("%Y-%m-%d"),
                                "index_code": code,
                                "split": split,
                                "model": model,
                                "target": target,
                                "pred_prob": float(pp),
                            }
                        )

                # 基线：方向任务 prevalence vs persistence；拐点任务以 prevalence 为 PR 基线
                base_aucs = []
                for bname in ("prevalence", "persistence", "logit_3f"):
                    if bname in split_metrics and np.isfinite(split_metrics[bname]["auc"]):
                        # 规划：对照基线=prevalence、20日动量持续性、3特征逻辑回归
                        if bname != "logit_3f" or True:
                            base_aucs.append((bname, split_metrics[bname]["auc"]))
                # 最佳基线不含待评估模型自身：比较时对每个模型分别算
                prevalence_pr = split_metrics.get("prevalence", {}).get("pr_auc", np.nan)

                for model, ev in split_metrics.items():
                    baseline_pool = []
                    for bname in ("prevalence", "persistence", "logit_3f"):
                        if bname == model:
                            continue
                        if bname in split_metrics and np.isfinite(split_metrics[bname]["auc"]):
                            baseline_pool.append(split_metrics[bname]["auc"])
                    best_base_auc = max(baseline_pool) if baseline_pool else np.nan
                    metric_rows.append(
                        {
                            "index_code": code,
                            "model": model,
                            "target": target,
                            "split": split,
                            "n": ev["n"],
                            "pos_rate": ev["pos_rate"],
                            "auc": ev["auc"],
                            "pr_auc": ev["pr_auc"],
                            "brier": ev["brier"],
                            "balanced_accuracy": ev["balanced_accuracy"],
                            "precision_top10": ev["precision_top10"],
                            "recall_top10": ev["recall_top10"],
                            "delta_auc_vs_best_baseline": (
                                ev["auc"] - best_base_auc if np.isfinite(ev["auc"]) and np.isfinite(best_base_auc) else np.nan
                            ),
                            "delta_pr_vs_prevalence": (
                                ev["pr_auc"] - prevalence_pr
                                if np.isfinite(ev["pr_auc"]) and np.isfinite(prevalence_pr)
                                else np.nan
                            ),
                        }
                    )

    pred_df = pd.DataFrame(pred_rows)
    met_df = pd.DataFrame(metric_rows)
    pred_df.to_csv(OUT_DIR / "market_predictions.csv", index=False)
    met_df.to_csv(OUT_DIR / "market_metrics.csv", index=False)

    # QA
    p300 = panel[panel["index_code"] == INDEX_PRIMARY]
    year_days = (
        p300.assign(year=p300["date"].dt.year)
        .groupby("year")["date"]
        .nunique()
        .to_dict()
    )
    miss_feat = {c: float(p300[c].isna().mean()) for c in FEATURE_FULL + ["volume_ratio"]}
    label_pos = {}
    for tgt in ALL_TARGETS:
        for split in ("train", "valid", "oos", "holdout"):
            sl = p300[(p300["split"] == split) & p300[tgt].notna()]
            label_pos[f"{tgt}.{split}.n"] = int(len(sl))
            label_pos[f"{tgt}.{split}.pos"] = int(sl[tgt].sum()) if len(sl) else 0
            label_pos[f"{tgt}.{split}.pos_rate"] = float(sl[tgt].mean()) if len(sl) else np.nan

    qlib_stock_codes = set()
    for p in (QLIB_DIR / "features").iterdir():
        if p.is_dir() and (p / "close.day.bin").exists():
            c = p.name.upper()
            if c.startswith(("SH000", "SZ399")):
                continue
            qlib_stock_codes.add(c)

    qa_items = {
        "paper": "NO",
        "live": "NO",
        "panel_start": PANEL_START,
        "panel_end": PANEL_END,
        "index_primary": INDEX_PRIMARY,
        "index_robust": INDEX_ROBUST,
        "st_filter": "OFF_SNAPSHOT_ONLY",
        "st_note": "证券主表特别处理为当前快照，非历史日频；T1 不做 ST 过滤",
        "rule_overbought_top": f"ret20>+{TURN_TH} AND breadth_ma20>{RULE_BREADTH_HIGH}",
        "rule_overbought_bottom": f"ret20<-{TURN_TH} AND breadth_ma20<{RULE_BREADTH_LOW}",
        "rule_threshold_note": "规格未给广度阈值，执行默认 0.70/0.30",
        "return_def_dir": "label_dir = 1 iff ln(P_t+h / P_t) > 0",
        "return_def_turn": "simple return; |past20| and |fut20| threshold 2%",
        "feature_timing": "all features use data <= t close",
        "label_timing": "labels use t+1..t+h; turn also uses t-20..t past window",
        "purge_horizon_days": HORIZON,
        "n_purge_primary": int((p300["split"] == "purge").sum()),
        "n_train_primary": int((p300["split"] == "train").sum()),
        "n_valid_primary": int((p300["split"] == "valid").sum()),
        "n_oos_primary": int((p300["split"] == "oos").sum()),
        "n_holdout_primary": int((p300["split"] == "holdout").sum()),
        "parquet_codes": len(parquet_codes),
        "master_codes": len(master_codes),
        "parquet_not_in_master": len(parquet_codes - master_codes),
        "master_not_in_parquet": len(master_codes - parquet_codes),
        "master_list_date_sentinel_2999": int((master["上市日"].astype(str) == "2999-12-31").sum()),
        "qlib_price_codes_ex_index": len(qlib_stock_codes),
        "qlib_not_in_parquet": len(qlib_stock_codes - parquet_codes),
        "parquet_not_in_qlib": len(parquet_codes - qlib_stock_codes),
        "suspend_limit_coverage": "旁路日线 2005-2026 停牌标记/涨跌停状态缺失率为 0",
        "breadth_end_reason": "旁路日线止于 2026-11-12，广度截止该日",
        "adv_dec_20_def": "(n_up20 - n_down20) / (n_up20 + n_down20); raw up/down ratio kept in panel as adv_dec_20_raw_ratio",
        "index_price_fill": "none; missing close stays NaN",
        "sh000985_close_nan_days": int(panel.loc[panel["index_code"]=="SH000985", "close"].isna().sum()),
        "sh000985_last_valid_close": str(panel.loc[(panel["index_code"]=="SH000985") & panel["close"].notna(), "date"].max().date()),
        **{f"year_days_{k}": v for k, v in year_days.items()},
        **{f"missing_rate_{k}": v for k, v in miss_feat.items()},
        **label_pos,
        **breadth_qa,
    }
    qa_df = pd.DataFrame({"item": list(qa_items.keys()), "value": [qa_items[k] for k in qa_items]})
    qa_df.to_csv(OUT_DIR / "market_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps(
            {
                "package": "Market_Direction_Turn_T1_v1",
                "paper": "NO",
                "live": "NO",
                "forward_untouched": True,
                "outputs": [
                    "market_panel.parquet",
                    "market_predictions.csv",
                    "market_metrics.csv",
                    "market_qa.csv",
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("wrote", OUT_DIR)
    print(met_df[(met_df["index_code"] == INDEX_PRIMARY) & (met_df["split"] == "oos")].to_string(index=False))


if __name__ == "__main__":
    main()
