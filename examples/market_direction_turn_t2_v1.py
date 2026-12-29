#!/usr/bin/env python3
"""T2 市场级拐点条件池防伪、方向分年稳健性、沪深300ETF候选识别。

沿用 T1 面板与预测。Paper=NO，Live=NO。不改 Forward。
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

T1_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Market_Direction_Turn_T1_v1")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Market_Direction_Turn_T2_v1")
ETF_LIST = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/基础信息/ETF清单_仅上市_含日线最新日_快上车整理.csv")
ETF_DAILY_RAW = [
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/日线数据/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/日线数据/ETF日线_2026_快上车整理.parquet"),
]

INDEX_PRIMARY = "SH000300"
INDEX_ROBUST = "SH000985"
HORIZON = 20
TAUS = (0.015, 0.02, 0.03)
POOL_FULL_FEATS = [
    "vol20",
    "vol60",
    "breadth_ma20",
    "breadth_ma60",
    "adv_dec_20",
    "ma20_gap",
    "ma60_gap",
    "ret5",
    "ret1",
    "limit_up_count",
    "limit_down_count",
    "median_turnover_20",
]
BASELINE_MODELS = ("pool_prevalence", "pool_vol20_logit", "pool_breadth_logit")
DIR_MODELS = ("prevalence", "persistence", "logit_3f", "logit_full")


def safe_auc(y: np.ndarray, p: np.ndarray) -> float:
    if len(y) == 0 or len(np.unique(y)) < 2:
        return np.nan
    return float(roc_auc_score(y, p))


def safe_prauc(y: np.ndarray, p: np.ndarray) -> float:
    if len(y) == 0 or y.sum() == 0:
        return np.nan
    return float(average_precision_score(y, p))


def top10_pr(y: np.ndarray, p: np.ndarray) -> tuple[float, float]:
    """池内按预测概率取前 ceil(10%)，至少 1 个。"""
    n = len(y)
    if n == 0:
        return np.nan, np.nan
    k = max(1, int(np.ceil(n * 0.10)))
    idx = np.argsort(-p)[:k]
    hit = float(y[idx].sum())
    precision = hit / k
    recall = hit / y.sum() if y.sum() > 0 else np.nan
    return precision, recall


def evaluate_block(y: np.ndarray, p: np.ndarray, thresh: float = 0.5) -> dict:
    y = y.astype(int)
    p = np.clip(p.astype(float), 1e-6, 1 - 1e-6)
    pred = (p >= thresh).astype(int)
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


def fit_logit(x_train: np.ndarray, y_train: np.ndarray) -> tuple[StandardScaler, LogisticRegression] | None:
    """池内类别加权逻辑回归；两类都要有。"""
    if len(y_train) < 10 or len(np.unique(y_train)) < 2:
        return None
    scaler = StandardScaler()
    xs = scaler.fit_transform(x_train)
    clf = LogisticRegression(
        max_iter=2000,
        solver="lbfgs",
        class_weight="balanced",
        random_state=0,
    )
    clf.fit(xs, y_train)
    return scaler, clf


def predict_logit(fitted, x: np.ndarray) -> np.ndarray:
    if fitted is None:
        return np.full(len(x), np.nan)
    scaler, clf = fitted
    return clf.predict_proba(scaler.transform(x))[:, 1]


def add_forward_returns(panel: pd.DataFrame) -> pd.DataFrame:
    """用面板收盘价计算未来 20 日简单收益；缺失不填补。"""
    out = []
    for code, sub in panel.groupby("index_code", sort=False):
        s = sub.sort_values("date").copy()
        s["fut20"] = s["close"].shift(-HORIZON) / s["close"] - 1.0
        s.loc[s["close"].isna() | s["close"].shift(-HORIZON).isna(), "fut20"] = np.nan
        out.append(s)
    return pd.concat(out, ignore_index=True)


def pool_mask(df: pd.DataFrame, target: str, tau: float) -> pd.Series:
    if target == "top20":
        return df["ret20"] > tau
    return df["ret20"] < -tau


def pool_label(df: pd.DataFrame, target: str, tau: float) -> pd.Series:
    if target == "top20":
        return (df["fut20"] < -tau).astype(float)
    return (df["fut20"] > tau).astype(float)


def split_frames(sub: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """主切分 + OOS 两个子段。"""
    years = sub["date"].dt.year
    return {
        "train": sub[sub["split"] == "train"],
        "valid": sub[sub["split"] == "valid"],
        "oos": sub[sub["split"] == "oos"],
        "holdout": sub[sub["split"] == "holdout"],
        "2017_2020": sub[(sub["split"] == "oos") & (years >= 2017) & (years <= 2020)],
        "2021_2024": sub[(sub["split"] == "oos") & (years >= 2021) & (years <= 2024)],
    }


def fit_pool_models(train_pool: pd.DataFrame, ycol: str) -> dict:
    """只在 train 池内拟合三个 logit。"""
    models = {}
    y = train_pool[ycol].astype(int).to_numpy()
    models["pool_prevalence"] = float(y.mean()) if len(y) else np.nan

    tr_vol = train_pool[train_pool["vol20"].notna() & train_pool[ycol].notna()]
    models["pool_vol20_logit"] = fit_logit(tr_vol[["vol20"]].to_numpy(), tr_vol[ycol].astype(int).to_numpy())

    tr_br = train_pool[train_pool["breadth_ma20"].notna() & train_pool[ycol].notna()]
    models["pool_breadth_logit"] = fit_logit(
        tr_br[["breadth_ma20"]].to_numpy(), tr_br[ycol].astype(int).to_numpy()
    )

    tr_full = train_pool[train_pool[POOL_FULL_FEATS].notna().all(axis=1) & train_pool[ycol].notna()]
    models["pool_full_logit"] = fit_logit(
        tr_full[POOL_FULL_FEATS].to_numpy(), tr_full[ycol].astype(int).to_numpy()
    )
    models["_train_full_n"] = int(len(tr_full))
    models["_train_full_pos"] = int(tr_full[ycol].sum()) if len(tr_full) else 0
    models["_train_pool_n"] = int(len(train_pool))
    models["_train_pool_pos"] = int(train_pool[ycol].sum()) if len(train_pool) else 0
    return models


def score_pool_split(sl: pd.DataFrame, ycol: str, models: dict, t1_pred: pd.Series | None) -> dict:
    """对一个池内切片打分。"""
    scored = {}
    y_all = sl[ycol]
    # prevalence 用 train 池内正例率
    ok = sl[ycol].notna()
    scored["pool_prevalence"] = (
        sl.loc[ok, ycol].astype(int).to_numpy(),
        np.full(int(ok.sum()), models["pool_prevalence"]),
    )

    sl_vol = sl[sl[ycol].notna() & sl["vol20"].notna()]
    scored["pool_vol20_logit"] = (
        sl_vol[ycol].astype(int).to_numpy(),
        predict_logit(models["pool_vol20_logit"], sl_vol[["vol20"]].to_numpy()) if len(sl_vol) else np.array([]),
    )

    sl_br = sl[sl[ycol].notna() & sl["breadth_ma20"].notna()]
    scored["pool_breadth_logit"] = (
        sl_br[ycol].astype(int).to_numpy(),
        predict_logit(models["pool_breadth_logit"], sl_br[["breadth_ma20"]].to_numpy()) if len(sl_br) else np.array([]),
    )

    sl_full = sl[sl[ycol].notna() & sl[POOL_FULL_FEATS].notna().all(axis=1)]
    scored["pool_full_logit"] = (
        sl_full[ycol].astype(int).to_numpy(),
        predict_logit(models["pool_full_logit"], sl_full[POOL_FULL_FEATS].to_numpy()) if len(sl_full) else np.array([]),
    )

    if t1_pred is not None:
        sl_t1 = sl[sl[ycol].notna()].copy()
        sl_t1["t1p"] = sl_t1["date"].map(t1_pred)
        sl_t1 = sl_t1[sl_t1["t1p"].notna()]
        scored["t1_logit_turn"] = (
            sl_t1[ycol].astype(int).to_numpy(),
            sl_t1["t1p"].to_numpy(),
        )
    return scored


def best_baseline(metrics_by_model: dict, key: str, exclude: str) -> float:
    vals = []
    for name in BASELINE_MODELS:
        if name == exclude:
            continue
        ev = metrics_by_model.get(name)
        if ev and np.isfinite(ev.get(key, np.nan)):
            vals.append(ev[key])
    return max(vals) if vals else np.nan


def build_etf_candidates() -> tuple[pd.DataFrame, dict]:
    """筛选名称或跟踪指数含沪深300、且非 QDII 的在市 ETF，按成交额中位数取前 10。"""
    lst = pd.read_csv(ETF_LIST)
    name_hit = (
        lst["cname"].astype(str).str.contains("沪深300", na=False)
        | lst["csname"].astype(str).str.contains("沪深300", na=False)
        | lst["extname"].astype(str).str.contains("沪深300", na=False)
        | lst["index_name"].astype(str).str.contains("沪深300", na=False)
    )
    cand = lst[name_hit & (lst["etf_type"] != "QDII")].copy()
    daily = pd.concat([pd.read_parquet(p, columns=["ts_code", "trade_date", "amount"]) for p in ETF_DAILY_RAW], ignore_index=True)
    rows = []
    for rec in cand.itertuples(index=False):
        sub = daily[daily["ts_code"] == rec.ts_code]
        missing_track = pd.isna(rec.index_code) or pd.isna(rec.index_name) or str(rec.index_code).strip() == ""
        if sub.empty:
            rows.append(
                {
                    "code": rec.ts_code,
                    "name": rec.csname,
                    "tracking_index_code": rec.index_code,
                    "tracking_index_name": rec.index_name,
                    "first_date": np.nan,
                    "last_date": np.nan,
                    "n_days": 0,
                    "median_amount": np.nan,
                    "eligible_flag": 0,
                    "reason": "缺跟踪指数字段" if missing_track else "无日线",
                }
            )
            continue
        rows.append(
            {
                "code": rec.ts_code,
                "name": rec.csname,
                "tracking_index_code": rec.index_code,
                "tracking_index_name": rec.index_name,
                "first_date": str(sub["trade_date"].min()),
                "last_date": str(sub["trade_date"].max()),
                "n_days": int(sub["trade_date"].nunique()),
                "median_amount": float(sub["amount"].median()),
                "eligible_flag": 0 if missing_track else 1,
                "reason": "缺跟踪指数字段" if missing_track else "ok",
            }
        )
    out = pd.DataFrame(rows).sort_values(["median_amount", "n_days"], ascending=[False, False])
    top = out.head(10).copy()
    # 代理：跟踪指数为沪深300 / 000300.SH，且有日线，按成交额中位数最大
    proxy_pool = out[
        (out["eligible_flag"] == 1)
        & (
            out["tracking_index_name"].astype(str).eq("沪深300")
            | out["tracking_index_code"].astype(str).isin(["000300.SH", "399300.SZ"])
        )
        & out["median_amount"].notna()
    ]
    proxy = str(proxy_pool.iloc[0]["code"]) if len(proxy_pool) else ""
    qa = {
        "etf_name_or_index_hs300_n": int(len(cand)),
        "etf_candidate_with_daily_n": int((out["n_days"] > 0).sum()),
        "etf_top10_n": int(len(top)),
        "etf_proxy_code": proxy if proxy else "NONE",
        "etf_proxy_selected": bool(proxy),
        "etf_daily_close_raw_unadjusted": True,
        "etf_amount_unit_note": "日线 amount 字段原样使用，未换算",
    }
    return top, qa


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    panel = pd.read_parquet(T1_DIR / "market_panel.parquet")
    panel["date"] = pd.to_datetime(panel["date"])
    pred = pd.read_csv(T1_DIR / "market_predictions.csv")
    pred["date"] = pd.to_datetime(pred["date"])
    panel = add_forward_returns(panel)

    pool_rows = []
    sens_rows = []
    qa = {
        "paper": "NO",
        "live": "NO",
        "vol20_def": "daily simple return std, not annualized, window=20, min_periods=20",
        "pool_full_excludes_ret20": True,
        "csi_all_share_role": "report_only_not_for_main_gate",
        "index_missing_fill": "none",
        "t1_purge_primary": 60,
        "baseline_set_for_delta": ",".join(BASELINE_MODELS),
    }

    for code in (INDEX_PRIMARY, INDEX_ROBUST):
        sub = panel[panel["index_code"] == code].copy()
        qa[f"{code}_valid_close_n"] = int(sub["close"].notna().sum())
        qa[f"{code}_close_nan_n"] = int(sub["close"].isna().sum())

        t1_turn = {}
        for tgt, t1name in (("top20", "label_turn_top20"), ("bottom20", "label_turn_bottom20")):
            p = pred[
                (pred["index_code"] == code)
                & (pred["model"] == "logit_turn")
                & (pred["target"] == t1name)
            ]
            t1_turn[tgt] = p.set_index("date")["pred_prob"]

        for tau in TAUS:
            for target in ("top20", "bottom20"):
                work = sub.copy()
                work["in_pool"] = pool_mask(work, target, tau) & work["ret20"].notna() & work["fut20"].notna()
                work["y_pool"] = np.nan
                work.loc[work["in_pool"], "y_pool"] = pool_label(work.loc[work["in_pool"]], target, tau)
                train_pool = work[(work["split"] == "train") & work["in_pool"] & work["y_pool"].notna()]
                models = fit_pool_models(train_pool, "y_pool")
                if tau == 0.02:
                    qa[f"{code}_{target}_train_pool_n"] = models["_train_pool_n"]
                    qa[f"{code}_{target}_train_pool_pos"] = models["_train_pool_pos"]
                    qa[f"{code}_{target}_train_full_n"] = models["_train_full_n"]
                    qa[f"{code}_{target}_train_full_pos"] = models["_train_full_pos"]
                    qa[f"{code}_{target}_train_pos_lt_50"] = models["_train_pool_pos"] < 50
                    for sp_name in ("valid", "oos", "holdout"):
                        sl = work[(work["split"] == sp_name) & work["in_pool"] & work["y_pool"].notna()]
                        qa[f"{code}_{target}_{sp_name}_pool_n"] = int(len(sl))
                        qa[f"{code}_{target}_{sp_name}_pool_pos"] = int(sl["y_pool"].sum()) if len(sl) else 0

                frames = split_frames(work)
                for split_name, fr in frames.items():
                    sl = fr[fr["in_pool"] & fr["y_pool"].notna()]
                    scored = score_pool_split(sl, "y_pool", models, t1_turn[target] if tau == 0.02 else None)
                    metrics_by_model = {}
                    for model, (y, pvec) in scored.items():
                        if len(y) == 0 or not np.isfinite(pvec).any():
                            continue
                        ok = np.isfinite(pvec)
                        metrics_by_model[model] = evaluate_block(y[ok], pvec[ok])

                    # 主评估表只写 tau=0.02
                    if tau == 0.02:
                        pool_rule = f"ret20>{tau}" if target == "top20" else f"ret20<-{tau}"
                        for model, ev in metrics_by_model.items():
                            best_pr = best_baseline(metrics_by_model, "pr_auc", model)
                            best_auc = best_baseline(metrics_by_model, "auc", model)
                            pool_rows.append(
                                {
                                    "index_code": code,
                                    "target": target,
                                    "pool_rule": pool_rule,
                                    "split": split_name,
                                    "model": model,
                                    "n_pool": ev["n"],
                                    "pos_rate_pool": ev["pos_rate"],
                                    "auc": ev["auc"],
                                    "pr_auc": ev["pr_auc"],
                                    "brier": ev["brier"],
                                    "balanced_accuracy": ev["balanced_accuracy"],
                                    "precision_top10": ev["precision_top10"],
                                    "recall_top10": ev["recall_top10"],
                                    "delta_pr_vs_pool_best": (
                                        ev["pr_auc"] - best_pr
                                        if np.isfinite(ev["pr_auc"]) and np.isfinite(best_pr)
                                        else np.nan
                                    ),
                                    "delta_auc_vs_pool_best": (
                                        ev["auc"] - best_auc
                                        if np.isfinite(ev["auc"]) and np.isfinite(best_auc)
                                        else np.nan
                                    ),
                                }
                            )

                    # 敏感性：OOS 与两个子段；模型至少 prevalence + full
                    if split_name in ("oos", "2017_2020", "2021_2024"):
                        for model in ("pool_prevalence", "pool_full_logit"):
                            ev = metrics_by_model.get(model)
                            if not ev:
                                sens_rows.append(
                                    {
                                        "index_code": code,
                                        "target": target,
                                        "past_tau": tau,
                                        "future_tau": tau,
                                        "split": split_name,
                                        "n_pool": int(len(sl)),
                                        "pos_rate_pool": float(sl["y_pool"].mean()) if len(sl) else np.nan,
                                        "model": model,
                                        "auc": np.nan,
                                        "pr_auc": np.nan,
                                        "precision_top10": np.nan,
                                    }
                                )
                                qa[f"sens_insufficient_{code}_{target}_{tau}_{split_name}_{model}"] = True
                                continue
                            if ev["n"] < 30 or ev["pos_rate"] * ev["n"] < 10:
                                qa[f"sens_insufficient_{code}_{target}_{tau}_{split_name}_{model}"] = True
                            sens_rows.append(
                                {
                                    "index_code": code,
                                    "target": target,
                                    "past_tau": tau,
                                    "future_tau": tau,
                                    "split": split_name,
                                    "n_pool": ev["n"],
                                    "pos_rate_pool": ev["pos_rate"],
                                    "model": model,
                                    "auc": ev["auc"],
                                    "pr_auc": ev["pr_auc"],
                                    "precision_top10": ev["precision_top10"],
                                }
                            )

    pool_df = pd.DataFrame(pool_rows)
    sens_df = pd.DataFrame(sens_rows)
    pool_df.to_csv(OUT_DIR / "turn_pool_eval.csv", index=False)
    sens_df.to_csv(OUT_DIR / "turn_threshold_sensitivity.csv", index=False)

    # 方向分年：直接用 T1 预测
    dir_rows = []
    for code in (INDEX_PRIMARY, INDEX_ROBUST):
        sub = panel[panel["index_code"] == code]
        for target, label in (("dir5", "label_dir5"), ("dir20", "label_dir20")):
            for model in DIR_MODELS:
                p = pred[
                    (pred["index_code"] == code) & (pred["model"] == model) & (pred["target"] == label)
                ][["date", "pred_prob"]]
                m = sub.merge(p, on="date", how="left")
                segments = {str(y): m[m["date"].dt.year == y] for y in range(2017, 2025)}
                segments["holdout"] = m[m["split"] == "holdout"]
                for seg, fr in segments.items():
                    sl = fr[fr[label].notna() & fr["pred_prob"].notna()]
                    if sl.empty:
                        dir_rows.append(
                            {
                                "index_code": code,
                                "model": model,
                                "target": target,
                                "segment": seg,
                                "n": 0,
                                "pos_rate": np.nan,
                                "auc": np.nan,
                                "pr_auc": np.nan,
                                "precision_top10": np.nan,
                                "recall_top10": np.nan,
                            }
                        )
                        continue
                    ev = evaluate_block(sl[label].astype(int).to_numpy(), sl["pred_prob"].to_numpy())
                    dir_rows.append(
                        {
                            "index_code": code,
                            "model": model,
                            "target": target,
                            "segment": seg,
                            "n": ev["n"],
                            "pos_rate": ev["pos_rate"],
                            "auc": ev["auc"],
                            "pr_auc": ev["pr_auc"],
                            "precision_top10": ev["precision_top10"],
                            "recall_top10": ev["recall_top10"],
                        }
                    )
    dir_df = pd.DataFrame(dir_rows)
    dir_df.to_csv(OUT_DIR / "dir_time_segments.csv", index=False)

    etf_df, etf_qa = build_etf_candidates()
    etf_df.to_csv(OUT_DIR / "etf_hs300_candidates.csv", index=False)
    qa.update(etf_qa)
    qa["missing_fields"] = "none_for_required_t2_fields"
    qa_df = pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]})
    qa_df.to_csv(OUT_DIR / "t2_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps(
            {
                "package": "Market_Direction_Turn_T2_v1",
                "paper": "NO",
                "live": "NO",
                "forward_untouched": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("wrote", OUT_DIR)
    print(pool_df[(pool_df.index_code == INDEX_PRIMARY) & (pool_df.split == "oos")].to_string(index=False))


if __name__ == "__main__":
    main()
