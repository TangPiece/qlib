#!/usr/bin/env python3
"""T5 个股绝对方向补算 + 个股拐点条件池首验。

沿用 T4 宇宙、切分、特征与预处理。默认 P80/P20、delay1_close。
Paper=NO，Live=NO。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

import stock_cs_direction_t3_v1 as t3
import stock_cs_direction_t4_v1 as t4

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T5_v1")
FEATURES = t3.FEATURES
ABS_SPLITS = ("valid", "oos", "holdout", "2017_2020", "2021_2024")
TURN_SPLITS = ("train", "valid", "oos", "holdout", "2017_2020", "2021_2024")
ABS_TAUS = (0.05, 0.10, 0.15)


def split_mask(panel: pd.DataFrame, split: str) -> pd.Series:
    """把 2017_2020 / 2021_2024 子段映射到 OOS 日期。"""
    if split == "2017_2020":
        return (panel["split"] == "oos") & (panel["date"] <= pd.Timestamp("2020-12-31"))
    if split == "2021_2024":
        return (panel["split"] == "oos") & (panel["date"] >= pd.Timestamp("2021-01-01"))
    return panel["split"] == split


def finite_mask(y: np.ndarray, s: np.ndarray) -> np.ndarray:
    y = np.asarray(y)
    s = np.asarray(s, dtype=float)
    return np.isfinite(y) & np.isfinite(s)


def safe_auc(y: np.ndarray, s: np.ndarray) -> float:
    m = finite_mask(y, s)
    y = np.asarray(y)[m]
    s = np.asarray(s, dtype=float)[m]
    if y.size < 2 or np.unique(y).size < 2:
        return np.nan
    if np.unique(s).size < 2:
        return 0.5
    return float(roc_auc_score(y, s))


def safe_pr(y: np.ndarray, s: np.ndarray) -> float:
    m = finite_mask(y, s)
    y = np.asarray(y)[m]
    s = np.asarray(s, dtype=float)[m]
    if y.size < 2 or np.unique(y).size < 2:
        return np.nan
    return float(average_precision_score(y, s))


def topk_stats(y: np.ndarray, s: np.ndarray) -> tuple[float, float]:
    """按预测分取前 ceil(10%)，至少 1 个，返回 precision / recall。"""
    n = int(y.size)
    if n == 0:
        return np.nan, np.nan
    k = max(1, int(np.ceil(0.1 * n)))
    order = np.argsort(-s, kind="mergesort")
    top = y[order][:k]
    prec = float(top.mean())
    rec = float(top.sum() / y.sum()) if y.sum() > 0 else np.nan
    return prec, rec


def build_panel() -> tuple[pd.DataFrame, dict]:
    """重建 T4 面板，并保留拐点池所需的原始 ret5/ret20/vol20。"""
    calendar = t3.read_calendar()
    master = pd.read_parquet(t3.SEC_MASTER)
    master["qlib_code"] = master["qlib_code"].astype(str).str.upper()
    list_date = pd.to_datetime(master["上市日"], errors="coerce")
    list_date = list_date.mask(list_date >= pd.Timestamp("2262-01-01"))
    delist_date = pd.to_datetime(master["退市日"], errors="coerce")
    master = master.assign(list_date=list_date, delist_date=delist_date)

    px = t3.load_parquet_daily()
    parquet_codes = sorted(px["qlib_code"].unique())
    qlib_codes = []
    for p in (t3.QLIB_DIR / "features").iterdir():
        if not p.is_dir() or not (p / "adjclose.day.bin").exists():
            continue
        code = p.name.upper()
        if code.startswith(("SH000", "SZ399", "BJ")):
            continue
        qlib_codes.append(code)
    codes = sorted(set(parquet_codes) & set(qlib_codes) & set(master["qlib_code"]))
    qx = t3.load_adjclose_panel(codes, calendar)
    df = px.merge(qx, on=["qlib_code", "date"], how="inner")
    df = df.merge(master[["qlib_code", "list_date", "delist_date"]], on="qlib_code", how="left")
    df = df.sort_values(["qlib_code", "date"]).reset_index(drop=True)
    adj_fwd = qx[["qlib_code", "date", "adjclose"]].copy()

    g = df.groupby("qlib_code", sort=False)
    df["ret1"] = g["adjclose"].pct_change(1, fill_method=None)
    df["ret5"] = g["adjclose"].pct_change(5, fill_method=None)
    df["ret20"] = g["adjclose"].pct_change(20, fill_method=None)
    df["ret60"] = g["adjclose"].pct_change(60, fill_method=None)
    df["vol20"] = g["ret1"].transform(lambda s: s.rolling(20, min_periods=20).std())
    df["vol60"] = g["ret1"].transform(lambda s: s.rolling(60, min_periods=60).std())
    ma20 = g["adjclose"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = g["adjclose"].transform(lambda s: s.rolling(60, min_periods=60).mean())
    df["ma20_gap"] = df["adjclose"] / ma20 - 1.0
    df["ma60_gap"] = df["adjclose"] / ma60 - 1.0
    vol = df["volume_q"].where(df["volume_q"].notna(), df["volume_p"])
    df["volume_used"] = vol
    df["vol_ma5"] = g["volume_used"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    df["vol_ma20"] = g["volume_used"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["volume_ratio5_20"] = df["vol_ma5"] / df["vol_ma20"]
    amt = df["amount_q"].where(df["amount_q"].notna(), df["amount_p"])
    df["amount_used"] = amt
    df["amount20"] = g["amount_used"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["log_amount20"] = np.log(df["amount20"].where(df["amount20"] > 0))
    df["turnover20"] = g["turnover"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    df["log_float_mcap"] = np.log(df["float_mcap"].where(df["float_mcap"] > 0))
    df["limit_up_count20"] = g["limit_state"].transform(lambda s: (s == 1).astype(float).rolling(20, min_periods=20).sum())
    df["limit_down_count20"] = g["limit_state"].transform(lambda s: (s == -1).astype(float).rolling(20, min_periods=20).sum())
    df["suspend_days20"] = g["suspend"].transform(lambda s: (s == 1).astype(float).rolling(20, min_periods=20).sum())

    cal_pos = {d: i for i, d in enumerate(calendar)}
    df["cal_i"] = df["date"].map(cal_pos)
    fut = adj_fwd.copy()
    fut["cal_i_fwd"] = fut["date"].map(cal_pos)
    tmp = fut.rename(columns={"adjclose": "adjclose_t20", "cal_i_fwd": "cal_i"})
    tmp["cal_i"] = tmp["cal_i"] - 20
    df = df.merge(tmp[["qlib_code", "cal_i", "adjclose_t20"]], on=["qlib_code", "cal_i"], how="left")
    tmp1 = fut.rename(columns={"adjclose": "adjclose_t1", "cal_i_fwd": "cal_i"})
    tmp1["cal_i"] = tmp1["cal_i"] - 1
    df = df.merge(tmp1[["qlib_code", "cal_i", "adjclose_t1"]], on=["qlib_code", "cal_i"], how="left")
    tmp21 = fut.rename(columns={"adjclose": "adjclose_t21", "cal_i_fwd": "cal_i"})
    tmp21["cal_i"] = tmp21["cal_i"] - 21
    df = df.merge(tmp21[["qlib_code", "cal_i", "adjclose_t21"]], on=["qlib_code", "cal_i"], how="left")

    df["fwd_ret20"] = df["adjclose_t20"] / df["adjclose"] - 1.0
    df.loc[df["adjclose"].isna() | df["adjclose_t20"].isna(), "fwd_ret20"] = np.nan
    df["fwd_ret20_delay1"] = df["adjclose_t21"] / df["adjclose_t1"] - 1.0
    df.loc[df["adjclose_t1"].isna() | df["adjclose_t21"].isna(), "fwd_ret20_delay1"] = np.nan

    df["date_pos"] = df["date"].map(cal_pos)
    df["list_pos"] = df["list_date"].map(lambda x: cal_pos.get(pd.Timestamp(x), np.nan) if pd.notna(x) else np.nan)
    listed_ok = df["list_date"].notna() & (df["date"] >= df["list_date"])
    not_delist = df["delist_date"].isna() | (df["date"] <= df["delist_date"])
    seasoned = (df["date_pos"] - df["list_pos"]) >= t3.LISTED_MIN_DAYS
    # T5 宇宙沿用 T4 主宇宙；delay1 不可计算在后续标签步骤剔除并计数
    universe = (
        (df["date"] >= t3.PANEL_START)
        & (df["date"] <= t3.PANEL_END)
        & listed_ok
        & not_delist
        & seasoned
        & (df["suspend"] != 1)
        & (df["volume_used"] > 0)
        & (df["limit_state"] == 0)
        & df["adjclose"].notna()
        & df["fwd_ret20"].notna()
    )
    use = df[universe].copy()
    use["split"] = t3.assign_split(use["date"], calendar)
    qa = {"purge_rows": int((use["split"] == "purge").sum())}
    use = use[use["split"].isin(["train", "valid", "oos", "holdout"])].copy()

    use["ret5_raw"] = use["ret5"]
    use["ret20_raw"] = use["ret20"]
    use["vol20_raw"] = use["vol20"]
    use, _ = t3.fill_daily_median(use, FEATURES)
    ranked = t3.daily_rank(use, FEATURES)
    ranked["y_rel20"] = (ranked["fwd_ret20"] > ranked.groupby("date")["fwd_ret20"].transform("median")).astype(int)
    ranked["y_abs20"] = (ranked["fwd_ret20"] > 0).astype(int)
    qa["holdout_rows"] = int((ranked["split"] == "holdout").sum())
    qa["delay1_uncomputable"] = int(ranked["fwd_ret20_delay1"].isna().sum())
    return ranked, qa


def add_delay_abs(panel: pd.DataFrame) -> pd.DataFrame:
    out = panel.copy()
    ok = out["fwd_ret20_delay1"].notna()
    out["y_abs20_delay1"] = np.nan
    out.loc[ok, "y_abs20_delay1"] = (out.loc[ok, "fwd_ret20_delay1"] > 0).astype(int)
    return out


def add_turn_pools(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """在当日可计算 delay1 的宇宙内，用原始 ret20 的 P80/P20 建拐点池。"""
    out = panel.copy()
    ok = out["fwd_ret20_delay1"].notna() & out["ret20_raw"].notna()
    base = out.loc[ok, ["date", "ret20_raw", "fwd_ret20_delay1"]].copy()
    p80_ret = base.groupby("date")["ret20_raw"].transform(lambda s: s.quantile(0.80))
    p20_ret = base.groupby("date")["ret20_raw"].transform(lambda s: s.quantile(0.20))
    p80_fwd = base.groupby("date")["fwd_ret20_delay1"].transform(lambda s: s.quantile(0.80))
    p20_fwd = base.groupby("date")["fwd_ret20_delay1"].transform(lambda s: s.quantile(0.20))
    out["pool_top"] = 0
    out["pool_bottom"] = 0
    out["turn_top"] = np.nan
    out["turn_bottom"] = np.nan
    idx = base.index
    out.loc[idx, "pool_top"] = (base["ret20_raw"] >= p80_ret).astype(int)
    out.loc[idx, "pool_bottom"] = (base["ret20_raw"] <= p20_ret).astype(int)
    top_idx = out.index[out["pool_top"] == 1]
    bot_idx = out.index[out["pool_bottom"] == 1]
    out.loc[top_idx, "turn_top"] = (out.loc[top_idx, "fwd_ret20_delay1"] <= p20_fwd.reindex(top_idx)).astype(int)
    out.loc[bot_idx, "turn_bottom"] = (out.loc[bot_idx, "fwd_ret20_delay1"] >= p80_fwd.reindex(bot_idx)).astype(int)
    qa = {
        "turn_label_uncomputable": int((~ok).sum()),
        "pool_top_rows": int((out["pool_top"] == 1).sum()),
        "pool_bottom_rows": int((out["pool_bottom"] == 1).sum()),
    }
    return out, qa


def average_precision_np(y: np.ndarray, s: np.ndarray) -> float:
    """按分数降序计算 Average Precision，对齐 sklearn 阶梯定义。"""
    y = np.asarray(y, dtype=int)
    s = np.asarray(s, dtype=float)
    npos = int(y.sum())
    if y.size == 0 or npos == 0 or npos == y.size:
        return np.nan
    order = np.argsort(-s, kind="mergesort")
    y_sorted = y[order]
    tp = np.cumsum(y_sorted)
    precision = tp / np.arange(1, y.size + 1)
    return float(precision[y_sorted == 1].sum() / npos)


def daily_rank_metrics(df: pd.DataFrame, ycol: str, scol: str) -> tuple[list, list, list, list, int]:
    """按日计算 AUC / PR-AUC / Top10；仅当日同时含正负类时计入 AUC。"""
    daily_auc, daily_pr, daily_prec, daily_rec = [], [], [], []
    n_invalid = 0
    if df.empty:
        return daily_auc, daily_pr, daily_prec, daily_rec, 0
    work = df[["date", ycol, scol]].dropna()
    work = work.sort_values(["date", scol], ascending=[True, False], kind="mergesort")
    for _, day in work.groupby("date", sort=False):
        y = day[ycol].to_numpy(dtype=int)
        s = day[scol].to_numpy(dtype=float)
        npos = int(y.sum())
        nneg = int(y.size - npos)
        if npos == 0 or nneg == 0:
            n_invalid += 1
            continue
        ranks = pd.Series(s).rank(method="average").to_numpy()
        auc = (ranks[y == 1].sum() - npos * (npos + 1) / 2.0) / (npos * nneg)
        daily_auc.append(float(auc))
        daily_pr.append(average_precision_np(y, s))
        prec, rec = topk_stats(y, s)
        daily_prec.append(prec)
        daily_rec.append(rec)
    return daily_auc, daily_pr, daily_prec, daily_rec, n_invalid


def eval_abs_frame(sub: pd.DataFrame, ycol: str, scol: str, pcol: str, train_pos: float) -> dict:
    """绝对方向：日均 AUC 仅在当日同时含正负类时计入。"""
    daily_auc, daily_pr, daily_prec, daily_rec, n_invalid = daily_rank_metrics(sub, ycol, scol)
    y_all = sub[ycol].to_numpy(dtype=int)
    s_all = sub[scol].to_numpy(dtype=float)
    p_all = sub[pcol].to_numpy(dtype=float)
    pred = (p_all >= 0.5).astype(int)
    pos_rate = float(y_all.mean()) if len(y_all) else np.nan
    pooled_auc = safe_auc(y_all, s_all)
    return {
        "n": int(len(sub)),
        "pos_rate": pos_rate,
        "daily_auc_mean": float(np.nanmean(daily_auc)) if daily_auc else np.nan,
        "daily_pr_auc_mean": float(np.nanmean(daily_pr)) if daily_pr else np.nan,
        "pooled_auc": pooled_auc,
        "pooled_pr_auc": safe_pr(y_all, s_all),
        "brier": float(brier_score_loss(y_all, np.clip(p_all, 0, 1))) if len(y_all) else np.nan,
        "balanced_accuracy": float(balanced_accuracy_score(y_all, pred)) if len(y_all) and np.unique(y_all).size == 2 else np.nan,
        "precision_top10": float(np.nanmean(daily_prec)) if daily_prec else np.nan,
        "recall_top10": float(np.nanmean(daily_rec)) if daily_rec else np.nan,
        "delta_auc_vs_prevalence": (pooled_auc - 0.5) if np.isfinite(pooled_auc) else np.nan,
        "n_days_valid_auc": int(len(daily_auc)),
        "n_days_invalid_auc": n_invalid,
        "train_pos_rate_used": train_pos,
    }


def eval_abs(panel: pd.DataFrame, ycol: str, scol: str, pcol: str, split: str, train_pos: float) -> dict:
    sub = panel.loc[split_mask(panel, split) & panel[ycol].notna()]
    return eval_abs_frame(sub, ycol, scol, pcol, train_pos)


def eval_turn(pool: pd.DataFrame, ycol: str, scol: str, pcol: str) -> dict:
    """拐点池内按日计算 AUC 再平均；PR-AUC 用池内样本合并后计算。"""
    if pool.empty:
        return {
            "n_pool": 0,
            "pos_rate_pool": np.nan,
            "auc": np.nan,
            "pr_auc": np.nan,
            "brier": np.nan,
            "balanced_accuracy": np.nan,
            "precision_top10": np.nan,
            "recall_top10": np.nan,
            "pos_n": 0,
        }
    pool = pool.loc[np.isfinite(pool[scol].to_numpy(dtype=float)) & pool[ycol].notna()].copy()
    if pool.empty:
        return {
            "n_pool": 0,
            "pos_rate_pool": np.nan,
            "auc": np.nan,
            "pr_auc": np.nan,
            "brier": np.nan,
            "balanced_accuracy": np.nan,
            "precision_top10": np.nan,
            "recall_top10": np.nan,
            "pos_n": 0,
        }
    y_all = pool[ycol].to_numpy(dtype=int)
    s_all = pool[scol].to_numpy(dtype=float)
    p_all = np.clip(pool[pcol].to_numpy(dtype=float), 0, 1)
    daily_auc, _, daily_prec, daily_rec, _ = daily_rank_metrics(pool, ycol, scol)
    pred = (p_all >= 0.5).astype(int)
    return {
        "n_pool": int(len(pool)),
        "pos_rate_pool": float(y_all.mean()) if len(y_all) else np.nan,
        "auc": float(np.nanmean(daily_auc)) if daily_auc else np.nan,
        "pr_auc": safe_pr(y_all, s_all),
        "brier": float(brier_score_loss(y_all, p_all)) if len(y_all) else np.nan,
        "balanced_accuracy": float(balanced_accuracy_score(y_all, pred)) if len(y_all) and np.unique(y_all).size == 2 else np.nan,
        "precision_top10": float(np.nanmean(daily_prec)) if daily_prec else np.nan,
        "recall_top10": float(np.nanmean(daily_rec)) if daily_rec else np.nan,
        "pos_n": int(y_all.sum()) if len(y_all) else 0,
    }


def minmax_prob(train_score: np.ndarray, score: np.ndarray) -> np.ndarray:
    lo = float(np.nanmin(train_score))
    hi = float(np.nanmax(train_score))
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        return np.full_like(score, 0.5, dtype=float)
    return np.clip((score - lo) / (hi - lo), 0.0, 1.0)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = OUT_DIR / "t5_panel_cache.parquet"
    qa_cache = OUT_DIR / "t5_panel_qa.json"
    if cache_path.exists() and qa_cache.exists():
        print("load cached panel...")
        panel = pd.read_parquet(cache_path)
        qa = json.loads(qa_cache.read_text(encoding="utf-8"))
    else:
        print("build panel...")
        panel, qa = build_panel()
        panel = add_delay_abs(panel)
        panel, turn_qa = add_turn_pools(panel)
        qa.update(turn_qa)
        panel.to_parquet(cache_path, index=False)
        qa_cache.write_text(json.dumps(qa, ensure_ascii=False), encoding="utf-8")
    print("panel rows", len(panel), "days", panel["date"].nunique())

    train = panel[panel["split"] == "train"]
    # T4 相对方向模型：沿用同一 train 拟合，不重训拐点池模型
    ridge = Ridge(alpha=1.0, random_state=0)
    ridge.fit(train[FEATURES].to_numpy(), train["y_rel20"].to_numpy())
    panel["score_ridge_rank"] = ridge.predict(panel[FEATURES].to_numpy())

    delay_train = panel[(panel["split"] == "train") & panel["y_abs20_delay1"].notna()]
    scaler = StandardScaler()
    xs = scaler.fit_transform(delay_train[FEATURES].to_numpy())
    logit_abs = LogisticRegression(C=1.0, max_iter=2000, solver="lbfgs", random_state=0)
    logit_abs.fit(xs, delay_train["y_abs20_delay1"].astype(int).to_numpy())
    panel["prob_logit_abs"] = logit_abs.predict_proba(scaler.transform(panel[FEATURES].to_numpy()))[:, 1]
    panel["score_logit_abs"] = panel["prob_logit_abs"]

    abs_train_pos = float(delay_train["y_abs20_delay1"].mean())
    panel["score_prevalence"] = abs_train_pos
    panel["prob_prevalence"] = abs_train_pos
    # 训练切片需在写入分数后重取，避免旧切片缺列
    train = panel[panel["split"] == "train"]
    panel["prob_ridge"] = minmax_prob(train["score_ridge_rank"].to_numpy(), panel["score_ridge_rank"].to_numpy())
    qa["y_abs20_delay1_train_pos"] = int(delay_train["y_abs20_delay1"].sum())
    qa["y_abs20_delay1_train_n"] = int(len(delay_train))
    qa["y_abs20_delay1_pos"] = int(panel["y_abs20_delay1"].fillna(0).sum())
    qa["y_abs20_pos"] = int(panel["y_abs20"].sum())
    qa["abs_train_pos_rate"] = abs_train_pos

    abs_rows = []
    abs_models = (
        ("prevalence", "score_prevalence", "prob_prevalence"),
        ("ridge_rank", "score_ridge_rank", "prob_ridge"),
        ("logit_abs_delay1", "score_logit_abs", "prob_logit_abs"),
    )
    for model, scol, pcol in abs_models:
        for split in ABS_SPLITS:
            ev = eval_abs(panel, "y_abs20_delay1", scol, pcol, split, abs_train_pos)
            abs_rows.append({"model": model, "split": split, **{k: ev[k] for k in ev if k not in ("n_days_invalid_auc", "train_pos_rate_used")}})
            qa[f"abs_invalid_auc_days_{model}_{split}"] = ev["n_days_invalid_auc"]
        # 成功标准需要 OOS 分年 pooled AUC；按年切片，避免复制全表
        for year in range(2017, 2025):
            year_sub = panel.loc[
                (panel["split"] == "oos")
                & (panel["date"].dt.year == year)
                & panel["y_abs20_delay1"].notna()
            ]
            ev = eval_abs_frame(year_sub, "y_abs20_delay1", scol, pcol, abs_train_pos)
            abs_rows.append({"model": model, "split": str(year), **{k: ev[k] for k in ev if k not in ("n_days_invalid_auc", "train_pos_rate_used")}})
            print("abs", model, year, "pooled_auc", ev["pooled_auc"])

    # 辅助绝对标签 y_abs20 只报告 OOS/holdout
    for model, scol, pcol in (("ridge_rank", "score_ridge_rank", "prob_ridge"), ("logit_abs_delay1", "score_logit_abs", "prob_logit_abs")):
        for split in ("oos", "holdout"):
            ev = eval_abs(panel, "y_abs20", scol, pcol, split, float(train["y_abs20"].mean()))
            qa[f"y_abs20_{model}_{split}_pooled_auc"] = ev["pooled_auc"]
            qa[f"y_abs20_{model}_{split}_pos_rate"] = ev["pos_rate"]

    # 拐点池分数：顶部取负向，底部取正向；基线用原始特征
    panel["score_top_ridge"] = -panel["score_ridge_rank"]
    panel["score_bot_ridge"] = panel["score_ridge_rank"]
    panel["score_top_logit"] = -panel["score_logit_abs"]
    panel["score_bot_logit"] = panel["score_logit_abs"]
    panel["prob_top_ridge"] = 1.0 - panel["prob_ridge"]
    panel["prob_bot_ridge"] = panel["prob_ridge"]
    panel["prob_top_logit"] = 1.0 - panel["prob_logit_abs"]
    panel["prob_bot_logit"] = panel["prob_logit_abs"]

    turn_rows = []
    for target, pool_col, ycol, ridge_s, ridge_p, logit_s, logit_p in (
        ("turn_top20", "pool_top", "turn_top", "score_top_ridge", "prob_top_ridge", "score_top_logit", "prob_top_logit"),
        ("turn_bottom20", "pool_bottom", "turn_bottom", "score_bot_ridge", "prob_bot_ridge", "score_bot_logit", "prob_bot_logit"),
    ):
        pool_all = panel[panel[pool_col] == 1].copy()
        train_pool = pool_all[pool_all["split"] == "train"]
        prev = float(train_pool[ycol].mean()) if len(train_pool) else np.nan
        pool_all["score_pool_prevalence"] = prev
        pool_all["prob_pool_prevalence"] = prev
        # 规格要求 pool_*_raw：分数直接用原始特征值，不做符号翻转
        # 原始基线缺失时用当日池内中位数，避免评价分数含 NaN
        for raw_col in ("ret20_raw", "ret5_raw", "vol20_raw"):
            med = pool_all.groupby("date")[raw_col].transform("median")
            pool_all[raw_col] = pool_all[raw_col].fillna(med)
        pool_all["score_pool_ret20_raw"] = pool_all["ret20_raw"]
        pool_all["score_pool_ret5_raw"] = pool_all["ret5_raw"]
        pool_all["score_pool_vol20_raw"] = pool_all["vol20_raw"]
        for raw_col in ("ret20_raw", "ret5_raw", "vol20_raw"):
            pool_all[f"prob_pool_{raw_col}"] = minmax_prob(
                train_pool[raw_col].to_numpy(),
                pool_all[raw_col].to_numpy(),
            )

        model_map = (
            ("pool_prevalence", "score_pool_prevalence", "prob_pool_prevalence"),
            ("pool_ret20_raw", "score_pool_ret20_raw", "prob_pool_ret20_raw"),
            ("pool_ret5_raw", "score_pool_ret5_raw", "prob_pool_ret5_raw"),
            ("pool_vol20_raw", "score_pool_vol20_raw", "prob_pool_vol20_raw"),
            ("ridge_rank_oriented", ridge_s, ridge_p),
            ("logit_abs_oriented", logit_s, logit_p),
        )
        for split in TURN_SPLITS:
            sub = pool_all.loc[split_mask(pool_all, split)]
            qa[f"{target}_{split}_n"] = int(len(sub))
            qa[f"{target}_{split}_pos"] = int(sub[ycol].sum()) if len(sub) else 0
            base_pr = []
            split_metrics = {}
            for model, scol, pcol in model_map:
                ev = eval_turn(sub, ycol, scol, pcol)
                split_metrics[model] = ev
                if model.startswith("pool_") and np.isfinite(ev["pr_auc"]):
                    base_pr.append(ev["pr_auc"])
            best_base = max(base_pr) if base_pr else np.nan
            for model, ev in split_metrics.items():
                delta = ev["pr_auc"] - best_base if np.isfinite(ev["pr_auc"]) and np.isfinite(best_base) else np.nan
                turn_rows.append(
                    {
                        "target": target,
                        "pool_rule": "p80_p20",
                        "split": split,
                        "model": model,
                        "n_pool": ev["n_pool"],
                        "pos_rate_pool": ev["pos_rate_pool"],
                        "auc": ev["auc"],
                        "pr_auc": ev["pr_auc"],
                        "brier": ev["brier"],
                        "balanced_accuracy": ev["balanced_accuracy"],
                        "precision_top10": ev["precision_top10"],
                        "recall_top10": ev["recall_top10"],
                        "delta_pr_vs_pool_best": delta,
                    }
                )

    # 绝对阈值描述：只输出 OOS 与两个子段
    abs_thr_rows = []
    delay_ok = panel["fwd_ret20_delay1"].notna() & panel["ret20_raw"].notna()
    for tau in ABS_TAUS:
        for target, pool_mask, y_mask, score_col, prob_col in (
            (
                "turn_top_abs",
                delay_ok & (panel["ret20_raw"] >= tau),
                panel["fwd_ret20_delay1"] <= -tau,
                "score_top_ridge",
                "prob_top_ridge",
            ),
            (
                "turn_bottom_abs",
                delay_ok & (panel["ret20_raw"] <= -tau),
                panel["fwd_ret20_delay1"] >= tau,
                "score_bot_ridge",
                "prob_bot_ridge",
            ),
        ):
            tmp = panel.loc[pool_mask].copy()
            tmp["y_abs_turn"] = y_mask.loc[tmp.index].astype(int)
            train_prev = float(tmp.loc[tmp["split"] == "train", "y_abs_turn"].mean()) if (tmp["split"] == "train").any() else np.nan
            tmp["score_pool_prevalence"] = train_prev
            tmp["prob_pool_prevalence"] = train_prev
            for split in ("oos", "2017_2020", "2021_2024"):
                sub = tmp.loc[split_mask(tmp, split)]
                qa[f"{target}_tau{tau}_{split}_n"] = int(len(sub))
                qa[f"{target}_tau{tau}_{split}_pos"] = int(sub["y_abs_turn"].sum()) if len(sub) else 0
                if len(sub) < 20 or sub["y_abs_turn"].sum() < 5:
                    qa[f"{target}_tau{tau}_{split}_insufficient"] = 1
                else:
                    qa[f"{target}_tau{tau}_{split}_insufficient"] = 0
                for model, scol, pcol in (
                    ("pool_prevalence", "score_pool_prevalence", "prob_pool_prevalence"),
                    ("ridge_rank_oriented", score_col, prob_col),
                ):
                    ev = eval_turn(sub, "y_abs_turn", scol, pcol)
                    abs_thr_rows.append(
                        {
                            "target": target,
                            "past_tau": tau,
                            "future_tau": tau,
                            "split": split,
                            "n_pool": ev["n_pool"],
                            "pos_rate_pool": ev["pos_rate_pool"],
                            "model": model,
                            "auc": ev["auc"],
                            "pr_auc": ev["pr_auc"],
                            "precision_top10": ev["precision_top10"],
                        }
                    )

    qa["pool_rule"] = "P80_P20"
    qa["delay_口径"] = "delay1_close"
    qa["ridge_rank_retrain"] = "NO_USE_T4_SCORE"
    qa["st_filter"] = "OFF_NO_HISTORICAL_DAILY_ST"
    qa["paper"] = "NO"
    qa["live"] = "NO"

    pd.DataFrame(abs_rows).to_csv(OUT_DIR / "stock_abs_metrics.csv", index=False)
    pd.DataFrame(turn_rows).to_csv(OUT_DIR / "stock_turn_pool_metrics.csv", index=False)
    pd.DataFrame(abs_thr_rows).to_csv(OUT_DIR / "stock_turn_abs_threshold.csv", index=False)
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(OUT_DIR / "stock_t5_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps({"package": "Stock_CS_Direction_T5_v1", "paper": "NO", "live": "NO", "forward_untouched": True}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(pd.DataFrame(abs_rows).query("split=='oos'")[["model", "pooled_auc", "pooled_pr_auc", "pos_rate"]].to_string(index=False))
    print(pd.DataFrame(turn_rows).query("split=='oos'")[["target", "model", "pr_auc", "precision_top10", "pos_rate_pool"]].to_string(index=False))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
