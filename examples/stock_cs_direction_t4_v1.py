#!/usr/bin/env python3
"""T4 个股方向稳健性复核与泄漏审计。

沿用 T3 宇宙、切分与预处理。Paper=NO，Live=NO。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

import stock_cs_direction_t3_v1 as t3

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T4_v1")
HORIZON = 20

GROUPS = {
    "G1": ["ret1", "ret5", "ret20", "ret60", "ma20_gap", "ma60_gap", "volume_ratio5_20"],
    "G2": ["vol20", "vol60", "log_amount20", "turnover20"],
    "G3": ["log_float_mcap"],
    "G4": ["limit_up_count20", "limit_down_count20", "suspend_days20"],
}
FEATURES = t3.FEATURES
SINGLE_BASELINES = ("rev5", "size")


FEATURE_AUDIT = [
    ("ret1", "adjclose_t / adjclose_t-1 - 1", -1, 0, "adjclose", 0),
    ("ret5", "adjclose_t / adjclose_t-5 - 1", -5, 0, "adjclose", 0),
    ("ret20", "adjclose_t / adjclose_t-20 - 1", -20, 0, "adjclose", 0),
    ("ret60", "adjclose_t / adjclose_t-60 - 1", -60, 0, "adjclose", 0),
    ("vol20", "std(ret1) over [t-19,t]", -19, 0, "adjclose", 0),
    ("vol60", "std(ret1) over [t-59,t]", -59, 0, "adjclose", 0),
    ("turnover20", "mean(turnover) over [t-19,t]", -19, 0, "turnover", 0),
    ("log_float_mcap", "log(float_mcap_t) if >0", 0, 0, "float_mcap", 0),
    ("log_amount20", "log(mean(amount) over [t-19,t])", -19, 0, "amount", 0),
    ("ma20_gap", "adjclose_t / mean(adjclose_[t-19,t]) - 1", -19, 0, "adjclose", 0),
    ("ma60_gap", "adjclose_t / mean(adjclose_[t-59,t]) - 1", -59, 0, "adjclose", 0),
    ("limit_up_count20", "count(limit_state==1) over [t-19,t]", -19, 0, "limit_state", 0),
    ("limit_down_count20", "count(limit_state==-1) over [t-19,t]", -19, 0, "limit_state", 0),
    ("suspend_days20", "count(suspend==1) over [t-19,t]", -19, 0, "suspend", 0),
    ("volume_ratio5_20", "mean(volume_[t-4,t]) / mean(volume_[t-19,t])", -19, 0, "volume", 0),
]


def icir_from_ic(ic: pd.Series) -> float:
    ic = ic.dropna()
    if len(ic) < 2:
        return np.nan
    std = float(ic.std(ddof=1))
    if std <= 0:
        return np.nan
    return float(ic.mean() / std * np.sqrt(242))


def eval_score(panel: pd.DataFrame, score_col: str, ret_col: str, split: str) -> dict:
    """按日计算 RankIC 与十分位 Top-Bottom。"""
    rows = []
    sub0 = panel[panel["split"] == split]
    for dt, sub in sub0.groupby("date", sort=True):
        if sub[score_col].nunique(dropna=True) < 2 or sub[ret_col].notna().sum() < 5:
            continue
        ic = t3.spearman_ic(sub[score_col], sub[ret_col])
        try:
            dec = pd.qcut(sub[score_col].rank(method="first"), 10, labels=False) + 1
        except ValueError:
            continue
        d1 = sub.loc[dec == 1, ret_col].mean()
        d10 = sub.loc[dec == 10, ret_col].mean()
        med = sub[ret_col].median()
        top_hit = float((sub.loc[dec == 10, ret_col] > med).mean())
        rows.append(
            {
                "date": dt,
                "rank_ic": ic,
                "top_minus_bottom": float(d10 - d1) if pd.notna(d10) and pd.notna(d1) else np.nan,
                "top_hit_rate": top_hit,
            }
        )
    daily = pd.DataFrame(rows)
    if daily.empty:
        return {
            "n_days": 0,
            "mean_rank_ic": np.nan,
            "icir": np.nan,
            "ic_positive_rate": np.nan,
            "top_minus_bottom": np.nan,
            "top_hit_rate": np.nan,
        }
    ic = daily["rank_ic"].dropna()
    return {
        "n_days": int(len(ic)),
        "mean_rank_ic": float(ic.mean()) if len(ic) else np.nan,
        "icir": icir_from_ic(ic),
        "ic_positive_rate": float((ic > 0).mean()) if len(ic) else np.nan,
        "top_minus_bottom": float(daily["top_minus_bottom"].mean()),
        "top_hit_rate": float(daily["top_hit_rate"].mean()),
    }


def fit_ridge(train: pd.DataFrame, feats: list[str], ycol: str) -> Ridge:
    model = Ridge(alpha=1.0, random_state=0)
    model.fit(train[feats].to_numpy(), train[ycol].to_numpy())
    return model


def fit_logit(train: pd.DataFrame, feats: list[str], ycol: str):
    scaler = StandardScaler()
    xs = scaler.fit_transform(train[feats].to_numpy())
    clf = LogisticRegression(C=1.0, max_iter=2000, solver="lbfgs", random_state=0)
    clf.fit(xs, train[ycol].to_numpy())
    return scaler, clf


def build_panel() -> tuple[pd.DataFrame, dict]:
    """重建 T3 宇宙面板，并附加 delay1 标签与分层字段。"""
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
    # t+20
    tmp = fut.rename(columns={"adjclose": "adjclose_t20", "cal_i_fwd": "cal_i"})
    tmp["cal_i"] = tmp["cal_i"] - 20
    df = df.merge(tmp[["qlib_code", "cal_i", "adjclose_t20"]], on=["qlib_code", "cal_i"], how="left")
    # t+1 / t+21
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

    # t+1 交易状态：用旁路下一交易日
    nxt = df[["qlib_code", "cal_i", "suspend", "limit_state"]].copy()
    nxt["cal_i"] = nxt["cal_i"] - 1
    nxt = nxt.rename(columns={"suspend": "suspend_t1", "limit_state": "limit_state_t1"})
    df = df.merge(nxt, on=["qlib_code", "cal_i"], how="left")

    df["date_pos"] = df["date"].map(cal_pos)
    df["list_pos"] = df["list_date"].map(lambda x: cal_pos.get(pd.Timestamp(x), np.nan) if pd.notna(x) else np.nan)
    listed_ok = df["list_date"].notna() & (df["date"] >= df["list_date"])
    not_delist = df["delist_date"].isna() | (df["date"] <= df["delist_date"])
    seasoned = (df["date_pos"] - df["list_pos"]) >= t3.LISTED_MIN_DAYS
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
    qa = {
        "purge_rows": int((use["split"] == "purge").sum()),
        "delay1_uncomputable_in_universe": int(use["fwd_ret20_delay1"].isna().sum()),
    }
    use = use[use["split"].isin(["train", "valid", "oos", "holdout"])].copy()

    # 缺失率在填充前记录
    miss = {c: float(use[c].isna().mean()) for c in FEATURES}
    use, _ = t3.fill_daily_median(use, FEATURES)
    ranked = t3.daily_rank(use, FEATURES)
    ranked["y_rel20"] = (ranked["fwd_ret20"] > ranked.groupby("date")["fwd_ret20"].transform("median")).astype(int)
    ranked["score_rev5"] = 1.0 - ranked["ret5"]
    ranked["score_size"] = 1.0 - ranked["log_float_mcap"]

    # 分层用填充后、rank 前的原始值
    ranked["mcap_bucket"] = ranked.groupby("date")["float_mcap"].transform(
        lambda s: pd.qcut(s.rank(method="first"), 5, labels=["Q1", "Q2", "Q3", "Q4", "Q5"])
    )
    ranked["amount_bucket"] = ranked.groupby("date")["amount20"].transform(
        lambda s: pd.qcut(s.rank(method="first"), 5, labels=["Q1", "Q2", "Q3", "Q4", "Q5"])
    )
    qa.update({f"missing_rate_{k}": v for k, v in miss.items()})
    qa["holdout_rows"] = int((ranked["split"] == "holdout").sum())
    qa["universe_lt_300_days"] = int((ranked.groupby("date").size() < 300).sum())
    return ranked, qa


def add_delay_labels(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    out = panel.copy()
    ok = out["fwd_ret20_delay1"].notna()
    tradable = ok & (out["suspend_t1"] == 0) & (out["limit_state_t1"] == 0)
    out["y_rel20_delay1"] = np.nan
    out.loc[ok, "y_rel20_delay1"] = (
        out.loc[ok, "fwd_ret20_delay1"] > out.loc[ok].groupby("date")["fwd_ret20_delay1"].transform("median")
    ).astype(int)
    qa = {
        "delay1_rows": int(ok.sum()),
        "delay1_tradable_rows": int(tradable.sum()),
        "delay1_uncomputable_rows": int((~ok).sum()),
    }
    return out, qa


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("build panel...")
    panel, qa = build_panel()
    panel, delay_qa = add_delay_labels(panel)
    qa.update(delay_qa)
    print("panel rows", len(panel), "days", panel["date"].nunique())

    train = panel[panel["split"] == "train"]
    metrics = []
    ablation = []

    def push_metrics(model, variant, split, ev, best_single=None):
        delta = np.nan
        if best_single is not None and np.isfinite(ev["mean_rank_ic"]) and np.isfinite(best_single):
            delta = ev["mean_rank_ic"] - best_single
        metrics.append({"model": model, "variant": variant, "split": split, **ev, "delta_ic_vs_best_single": delta})

    # 主模型
    ridge = fit_ridge(train, FEATURES, "y_rel20")
    scaler, logit = fit_logit(train, FEATURES, "y_rel20")
    panel["score_ridge_rank"] = ridge.predict(panel[FEATURES].to_numpy())
    panel["score_logit_rank"] = logit.predict_proba(scaler.transform(panel[FEATURES].to_numpy()))[:, 1]

    single_oos = {}
    single_rows = []
    for feat in FEATURES:
        group = next(g for g, cols in GROUPS.items() if feat in cols)
        for split in ("oos", "holdout"):
            ev = eval_score(panel, feat, "fwd_ret20", split)
            single_rows.append({"feature": feat, "group": group, "split": split, **{k: ev[k] for k in ["n_days", "mean_rank_ic", "icir", "ic_positive_rate", "top_minus_bottom"]}})
            if split == "oos":
                single_oos[feat] = ev["mean_rank_ic"]
    best_single = max(v for v in single_oos.values() if np.isfinite(v))
    qa["best_single_feature_oos"] = max(single_oos, key=lambda k: single_oos[k] if np.isfinite(single_oos[k]) else -np.inf)
    qa["best_single_feature_oos_ic"] = best_single

    for model, col in (("ridge_rank", "score_ridge_rank"), ("logit_rank", "score_logit_rank"), ("rev5", "score_rev5"), ("size", "score_size")):
        for split in ("oos", "holdout"):
            ev = eval_score(panel, col, "fwd_ret20", split)
            push_metrics(model, "main", split, ev, best_single if split == "oos" else None)

    # delay1：用 delay 标签重训
    train_d = panel[(panel["split"] == "train") & panel["y_rel20_delay1"].notna()]
    ridge_d = fit_ridge(train_d, FEATURES, "y_rel20_delay1")
    scaler_d, logit_d = fit_logit(train_d, FEATURES, "y_rel20_delay1")
    panel["score_ridge_delay"] = ridge_d.predict(panel[FEATURES].to_numpy())
    panel["score_logit_delay"] = logit_d.predict_proba(scaler_d.transform(panel[FEATURES].to_numpy()))[:, 1]
    qa["delay_train_pos"] = int(train_d["y_rel20_delay1"].sum())
    qa["delay_train_n"] = int(len(train_d))

    delay_panel = panel[panel["fwd_ret20_delay1"].notna()].copy()
    tradable_panel = delay_panel[(delay_panel["suspend_t1"] == 0) & (delay_panel["limit_state_t1"] == 0)].copy()
    for variant, src in (("delay1_close", delay_panel), ("delay1_tradable", tradable_panel)):
        for model, col in (("ridge_rank", "score_ridge_delay"), ("logit_rank", "score_logit_delay"), ("rev5", "score_rev5")):
            for split in ("oos", "holdout"):
                ev = eval_score(src, col, "fwd_ret20_delay1", split)
                push_metrics(model, variant, split, ev, None)

    # 剔除小宇宙日
    day_n = panel.groupby("date")["qlib_code"].transform("size")
    big = panel[day_n >= 300]
    for split in ("oos", "holdout"):
        ev = eval_score(big, "score_ridge_rank", "fwd_ret20", split)
        push_metrics("ridge_rank", "exclude_small_universe", split, ev, best_single if split == "oos" else None)

    # 消融
    def run_ablation(name, feats, dropped, included):
        mdl = fit_ridge(train, feats, "y_rel20")
        panel[f"score_{name}"] = mdl.predict(panel[feats].to_numpy())
        qa[f"ablation_train_n_{name}"] = int(len(train))
        qa[f"ablation_train_pos_{name}"] = int(train["y_rel20"].sum())
        for split in ("oos", "holdout"):
            ev = eval_score(panel, f"score_{name}", "fwd_ret20", split)
            push_metrics("ridge_rank", name, split, ev, best_single if split == "oos" else None)
            ablation.append(
                {
                    "model": "ridge_rank",
                    "dropped_group": dropped,
                    "included_groups": included,
                    "split": split,
                    "n_days": ev["n_days"],
                    "mean_rank_ic": ev["mean_rank_ic"],
                    "icir": ev["icir"],
                    "top_minus_bottom": ev["top_minus_bottom"],
                }
            )

    for gname in GROUPS:
        feats = [f for f in FEATURES if f not in GROUPS[gname]]
        run_ablation(f"drop_{gname}", feats, gname, "+".join([g for g in GROUPS if g != gname]))
    for gname, feats in GROUPS.items():
        run_ablation(f"only_{gname}", feats, "", gname)
    feats_123 = GROUPS["G1"] + GROUPS["G2"] + GROUPS["G3"]
    run_ablation("only_G1G2G3", feats_123, "G4", "G1+G2+G3")

    # 分层 IC：在分位内重新算 RankIC
    q_rows = []
    for split in ("oos", "holdout"):
        sub = panel[panel["split"] == split]
        for bucket_type, col in (("mcap", "mcap_bucket"), ("amount", "amount_bucket")):
            for bucket in ["Q1", "Q2", "Q3", "Q4", "Q5"]:
                b = sub[sub[col] == bucket]
                ev = eval_score(b, "score_ridge_rank", "fwd_ret20", split)
                q_rows.append(
                    {
                        "split": split,
                        "model": "ridge_rank",
                        "bucket_type": bucket_type,
                        "bucket": bucket,
                        "n_days": ev["n_days"],
                        "mean_rank_ic": ev["mean_rank_ic"],
                        "top_minus_bottom": ev["top_minus_bottom"],
                    }
                )
                qa[f"quantile_rows_{split}_{bucket_type}_{bucket}"] = int(len(b))

    # 泄漏审计
    leak_rows = []
    n_leak = 0
    n_unknown = 0
    for feat, definition, w0, w1, fields, flag in FEATURE_AUDIT:
        leak_rows.append(
            {
                "feature": feat,
                "definition": definition,
                "window_start_offset": w0,
                "window_end_offset": w1,
                "uses_fields": fields,
                "leakage_flag": flag,
                "missing_rate": qa.get(f"missing_rate_{feat}", np.nan),
            }
        )
        if flag == 1:
            n_leak += 1
        if flag == "unknown":
            n_unknown += 1
    qa["leakage_flag_1_n"] = n_leak
    qa["leakage_flag_unknown_n"] = n_unknown
    qa["st_filter"] = "OFF_NO_HISTORICAL_DAILY_ST"
    qa["paper"] = "NO"
    qa["live"] = "NO"
    qa["ridge_coef"] = json.dumps({f: float(c) for f, c in zip(FEATURES, ridge.coef_)}, ensure_ascii=False)

    pd.DataFrame(metrics).to_csv(OUT_DIR / "stock_robustness_metrics.csv", index=False)
    pd.DataFrame(ablation).to_csv(OUT_DIR / "stock_feature_ablation.csv", index=False)
    pd.DataFrame(single_rows).to_csv(OUT_DIR / "stock_single_feature_ic.csv", index=False)
    pd.DataFrame(q_rows).to_csv(OUT_DIR / "stock_quantile_ic.csv", index=False)
    pd.DataFrame(leak_rows).to_csv(OUT_DIR / "stock_leakage_audit.csv", index=False)
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(OUT_DIR / "stock_robust_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps({"package": "Stock_CS_Direction_T4_v1", "paper": "NO", "live": "NO", "forward_untouched": True}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(pd.DataFrame(metrics).query("split=='oos' and model=='ridge_rank'")[["variant", "mean_rank_ic", "icir", "top_minus_bottom"]].to_string(index=False))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
