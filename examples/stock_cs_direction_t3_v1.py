#!/usr/bin/env python3
"""T3 个股截面 20 日方向基准包。

主宇宙为可映射到旁路日线的沪深 A 股，剔除北交所。
特征只用 <=t，标签用 t+20 复权收益。Paper=NO，Live=NO。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

QLIB_DIR = Path("/Users/900game/.qlib/qlib_data/cn_data")
PARQUET_DAILY = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/daily")
SEC_MASTER = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/security/security_master.parquet")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T3_v1")

PANEL_START = "2005-01-04"
PANEL_END = "2026-11-12"
LOAD_START = "2004-01-02"
HORIZON = 20
LISTED_MIN_DAYS = 60
MIN_UNIVERSE_WARN = 300

TRAIN_START, TRAIN_END = "2005-01-04", "2014-12-31"
VALID_START, VALID_END = "2015-01-05", "2016-12-30"
OOS_START, OOS_END = "2017-01-03", "2024-12-31"
HOLD_START = "2025-01-02"

FEATURES = [
    "ret1",
    "ret5",
    "ret20",
    "ret60",
    "vol20",
    "vol60",
    "turnover20",
    "log_float_mcap",
    "log_amount20",
    "ma20_gap",
    "ma60_gap",
    "limit_up_count20",
    "limit_down_count20",
    "suspend_days20",
    "volume_ratio5_20",
]
BASELINES = ("prevalence", "rev5", "mom20", "size", "combo_equal")
MODELS = BASELINES + ("ridge_rank", "logit_rank")


def read_calendar() -> pd.DatetimeIndex:
    days = [x.strip() for x in (QLIB_DIR / "calendars" / "day.txt").read_text().splitlines() if x.strip()]
    return pd.DatetimeIndex(pd.to_datetime(days))


def read_qlib_bin(code: str, field: str, calendar: pd.DatetimeIndex) -> pd.Series:
    """读取 Qlib day.bin；非正价格视为缺失，不填补。"""
    path = QLIB_DIR / "features" / code.lower() / f"{field}.day.bin"
    if not path.exists():
        return pd.Series(dtype=float)
    raw = np.fromfile(path, dtype="<f4")
    if raw.size < 2:
        return pd.Series(dtype=float)
    start = int(raw[0])
    vals = raw[1:].astype(float)
    idx = calendar[start : start + len(vals)]
    s = pd.Series(vals, index=idx)
    if field in ("close", "adjclose"):
        s = s.mask(s <= 0)
    return s.replace([np.inf, -np.inf], np.nan)


def load_parquet_daily() -> pd.DataFrame:
    cols = [
        "qlib_code",
        "日期",
        "成交量(股)",
        "成交额(元)",
        "换手率(%)",
        "停牌标记",
        "涨跌停状态",
        "流通市值(元)",
        "总市值(元)",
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
    df["volume_p"] = df["成交量(股)"].astype(float)
    df["amount_p"] = df["成交额(元)"].astype(float)
    df["turnover"] = df["换手率(%)"].astype(float)
    df["suspend"] = df["停牌标记"].fillna(0).astype(int)
    df["limit_state"] = df["涨跌停状态"].fillna(9).astype(int)
    df["float_mcap"] = df["流通市值(元)"].astype(float)
    df["total_mcap"] = df["总市值(元)"].astype(float)
    return df[
        [
            "qlib_code",
            "date",
            "volume_p",
            "amount_p",
            "turnover",
            "suspend",
            "limit_state",
            "float_mcap",
            "total_mcap",
        ]
    ]


def load_adjclose_panel(codes: list[str], calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """批量读取 Qlib adjclose / volume / amount。"""
    rows = []
    cal = calendar[(calendar >= LOAD_START) & (calendar <= calendar.max())]
    for i, code in enumerate(codes):
        adj = read_qlib_bin(code, "adjclose", calendar)
        vol = read_qlib_bin(code, "volume", calendar)
        amt = read_qlib_bin(code, "amount", calendar)
        if adj.empty:
            continue
        idx = adj.index.intersection(cal)
        tmp = pd.DataFrame(
            {
                "qlib_code": code,
                "date": idx,
                "adjclose": adj.reindex(idx).to_numpy(),
                "volume_q": vol.reindex(idx).to_numpy() if not vol.empty else np.nan,
                "amount_q": amt.reindex(idx).to_numpy() if not amt.empty else np.nan,
            }
        )
        rows.append(tmp)
        if (i + 1) % 1000 == 0:
            print("loaded qlib", i + 1, "/", len(codes))
    return pd.concat(rows, ignore_index=True)


def assign_split(dates: pd.Series, calendar: pd.DatetimeIndex) -> pd.Series:
    """沿用 T1 切分与 20 日 purge。"""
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
        return cal[max(0, i - HORIZON)]

    train_purge_from = purge_start(valid_first)
    valid_purge_from = purge_start(oos_first)
    oos_purge_from = purge_start(hold_first)

    uniq = pd.DatetimeIndex(pd.to_datetime(dates).unique())
    mapping = {}
    for d in uniq:
        if d < pd.Timestamp(PANEL_START) or d > pd.Timestamp(PANEL_END):
            mapping[d] = "out"
        elif pd.Timestamp(TRAIN_START) <= d <= pd.Timestamp(TRAIN_END):
            mapping[d] = "purge" if d >= train_purge_from else "train"
        elif pd.Timestamp(VALID_START) <= d <= pd.Timestamp(VALID_END):
            mapping[d] = "purge" if d >= valid_purge_from else "valid"
        elif pd.Timestamp(OOS_START) <= d <= pd.Timestamp(OOS_END):
            mapping[d] = "purge" if d >= oos_purge_from else "oos"
        elif d >= pd.Timestamp(HOLD_START):
            mapping[d] = "holdout"
        else:
            mapping[d] = "purge"
    return pd.to_datetime(dates).map(mapping)


def daily_rank(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """每日截面 rank，标准化到 (0,1]。"""
    out = df.copy()
    for c in cols:
        out[c] = out.groupby("date")[c].rank(method="average", pct=True)
    return out


def fill_daily_median(df: pd.DataFrame, cols: list[str]) -> tuple[pd.DataFrame, dict]:
    """缺失用当日截面中位数填充，并记录填充前缺失率。"""
    miss = {c: float(df[c].isna().mean()) for c in cols}
    out = df.copy()
    for c in cols:
        med = out.groupby("date")[c].transform("median")
        out[c] = out[c].fillna(med)
    return out, miss


def spearman_ic(x: pd.Series, y: pd.Series) -> float:
    if x.notna().sum() < 5:
        return np.nan
    return float(x.corr(y, method="spearman"))


def summarize_split(daily: pd.DataFrame) -> dict:
    ic = daily["rank_ic"].dropna()
    n_days = int(len(ic))
    mean_ic = float(ic.mean()) if n_days else np.nan
    std_ic = float(ic.std(ddof=1)) if n_days > 1 else np.nan
    icir = float(mean_ic / std_ic * np.sqrt(242)) if std_ic and std_ic > 0 else np.nan
    return {
        "n_days": n_days,
        "mean_rank_ic": mean_ic,
        "icir": icir,
        "ic_positive_rate": float((ic > 0).mean()) if n_days else np.nan,
        "top_minus_bottom": float(daily["top_minus_bottom"].mean()) if len(daily) else np.nan,
        "top_hit_rate": float(daily["top_hit_rate"].mean()) if len(daily) else np.nan,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    calendar = read_calendar()
    master = pd.read_parquet(SEC_MASTER)
    master["qlib_code"] = master["qlib_code"].astype(str).str.upper()
    list_date = pd.to_datetime(master["上市日"], errors="coerce")
    list_date = list_date.mask(list_date >= pd.Timestamp("2262-01-01"))
    delist_date = pd.to_datetime(master["退市日"], errors="coerce")
    master = master.assign(list_date=list_date, delist_date=delist_date)

    print("load parquet...")
    px = load_parquet_daily()
    parquet_codes = sorted(px["qlib_code"].unique())
    qlib_codes = []
    bj_codes = []
    for p in (QLIB_DIR / "features").iterdir():
        if not p.is_dir() or not (p / "adjclose.day.bin").exists():
            continue
        code = p.name.upper()
        if code.startswith(("SH000", "SZ399")):
            continue
        if code.startswith("BJ"):
            bj_codes.append(code)
            continue
        qlib_codes.append(code)
    codes = sorted(set(parquet_codes) & set(qlib_codes) & set(master["qlib_code"]))
    print("mapped codes", len(codes), "bj qlib", len(bj_codes), "parquet", len(parquet_codes))

    print("load qlib adjclose...")
    qx = load_adjclose_panel(codes, calendar)
    df = px.merge(qx, on=["qlib_code", "date"], how="inner")
    df = df.merge(master[["qlib_code", "list_date", "delist_date", "板块"]], on="qlib_code", how="left")
    df = df.sort_values(["qlib_code", "date"]).reset_index(drop=True)
    # 标签需要面板末日之后的复权价；旁路日线止于 PANEL_END，故单独保留 Qlib adjclose
    adj_fwd = qx[["qlib_code", "date", "adjclose"]].copy()

    # 价格特征只用 Qlib adjclose；成交量优先 Qlib，缺失不拿未复权 close 替代价格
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

    # 未来 20 个交易日复权收益：按日历对齐，不按个股行号硬移
    cal_pos = {d: i for i, d in enumerate(calendar)}
    df["cal_i"] = df["date"].map(cal_pos)
    fut = adj_fwd.copy()
    fut["cal_i"] = fut["date"].map(cal_pos) - HORIZON
    fut = fut.rename(columns={"adjclose": "adjclose_fwd"})[["qlib_code", "cal_i", "adjclose_fwd"]]
    df = df.merge(fut, on=["qlib_code", "cal_i"], how="left")
    df["fwd_ret20"] = df["adjclose_fwd"] / df["adjclose"] - 1.0
    df.loc[df["adjclose"].isna() | df["adjclose_fwd"].isna(), "fwd_ret20"] = np.nan

    # 宇宙过滤
    cal_index = cal_pos
    df["date_pos"] = df["date"].map(cal_index)
    df["list_pos"] = df["list_date"].map(lambda x: cal_index.get(pd.Timestamp(x), np.nan) if pd.notna(x) else np.nan)
    listed_ok = df["list_date"].notna() & (df["date"] >= df["list_date"])
    not_delist = df["delist_date"].isna() | (df["date"] <= df["delist_date"])
    seasoned = (df["date_pos"] - df["list_pos"]) >= LISTED_MIN_DAYS
    not_suspend = df["suspend"] != 1
    vol_ok = df["volume_used"] > 0
    limit_ok = df["limit_state"] == 0
    in_window = (df["date"] >= PANEL_START) & (df["date"] <= PANEL_END)
    adj_ok = df["adjclose"].notna()

    qa_counts = {
        "rows_mapped": int(len(df)),
        "drop_out_of_window": int((~in_window).sum()),
        "drop_not_listed_or_delisted": int((in_window & ~(listed_ok & not_delist)).sum()),
        "drop_seasoning": int((in_window & listed_ok & not_delist & ~seasoned).sum()),
        "drop_suspend": int((in_window & listed_ok & not_delist & seasoned & ~not_suspend).sum()),
        "drop_volume": int((in_window & listed_ok & not_delist & seasoned & not_suspend & ~vol_ok).sum()),
        "drop_limit_or_noprice": int(
            (in_window & listed_ok & not_delist & seasoned & not_suspend & vol_ok & ~limit_ok).sum()
        ),
        "drop_adjclose_missing": int(
            (in_window & listed_ok & not_delist & seasoned & not_suspend & vol_ok & limit_ok & ~adj_ok).sum()
        ),
    }
    universe = in_window & listed_ok & not_delist & seasoned & not_suspend & vol_ok & limit_ok & adj_ok
    label_ok = df["fwd_ret20"].notna()
    qa_counts["drop_fwd_ret_uncomputable"] = int((universe & ~label_ok).sum())
    use = df[universe & label_ok].copy()
    use["split"] = assign_split(use["date"], calendar)
    qa_counts["purge_rows"] = int((use["split"] == "purge").sum())
    use = use[use["split"].isin(["train", "valid", "oos", "holdout"])].copy()

    univ_n = use.groupby("date").size()
    qa_counts["universe_n_median"] = float(univ_n.median()) if len(univ_n) else np.nan
    qa_counts["universe_n_min"] = int(univ_n.min()) if len(univ_n) else 0
    qa_counts["universe_n_max"] = int(univ_n.max()) if len(univ_n) else 0
    qa_counts["days_universe_lt_300"] = int((univ_n < MIN_UNIVERSE_WARN).sum())
    qa_counts["bj_qlib_excluded"] = int(len(bj_codes))
    qa_counts["bj_in_parquet"] = int(sum(1 for c in parquet_codes if str(c).startswith("BJ")))
    qa_counts["st_filter"] = "OFF_NO_HISTORICAL_DAILY_ST"
    qa_counts["turnover_unit"] = "percent"
    qa_counts["float_mcap_unit"] = "CNY"
    qa_counts["limit_state_9_excluded"] = True
    qa_counts["adjclose_source"] = "qlib_adjclose_no_raw_substitute"

    print("universe rows", len(use), "days", use["date"].nunique())
    use, miss = fill_daily_median(use, FEATURES)
    ranked = daily_rank(use, FEATURES)
    # 标签
    ranked["y_rel20"] = (
        ranked["fwd_ret20"] > ranked.groupby("date")["fwd_ret20"].transform("median")
    ).astype(int)
    ranked["y_abs20"] = (ranked["fwd_ret20"] > 0).astype(int)

    # 基线分数：已是当日截面 rank
    ranked["score_prevalence"] = np.nan  # 后面填 train 正例率
    ranked["score_rev5"] = 1.0 - ranked["ret5"]
    ranked["score_mom20"] = ranked["ret20"]
    ranked["score_size"] = 1.0 - ranked["log_float_mcap"]
    ranked["score_combo_equal"] = (ranked["score_rev5"] + ranked["score_mom20"] + ranked["score_size"]) / 3.0

    train = ranked[ranked["split"] == "train"].copy()
    pos_rate = float(train["y_rel20"].mean())
    ranked["score_prevalence"] = pos_rate

    x_train = train[FEATURES].to_numpy()
    y_train = train["y_rel20"].to_numpy()
    # 岭回归直接拟合相对标签；排序评价仍用连续得分
    ridge = Ridge(alpha=1.0, random_state=0)
    ridge.fit(x_train, y_train)
    ranked["score_ridge_rank"] = ridge.predict(ranked[FEATURES].to_numpy())

    scaler = StandardScaler()
    xs = scaler.fit_transform(x_train)
    logit = LogisticRegression(C=1.0, max_iter=2000, solver="lbfgs", random_state=0)
    logit.fit(xs, y_train)
    ranked["score_logit_rank"] = logit.predict_proba(scaler.transform(ranked[FEATURES].to_numpy()))[:, 1]

    daily_rows = []
    decile_acc = []
    for model in MODELS:
        scol = f"score_{model}"
        for dt, sub in ranked.groupby("date", sort=True):
            split = sub["split"].iloc[0]
            ic = spearman_ic(sub[scol], sub["fwd_ret20"])
            # 十分位：按得分从低到高
            try:
                dec = pd.qcut(sub[scol].rank(method="first"), 10, labels=False) + 1
            except ValueError:
                dec = pd.Series(np.nan, index=sub.index)
            tmp = sub.copy()
            tmp["decile"] = dec
            d1 = tmp.loc[tmp["decile"] == 1, "fwd_ret20"].mean()
            d10 = tmp.loc[tmp["decile"] == 10, "fwd_ret20"].mean()
            univ_med = tmp["fwd_ret20"].median()
            top_hit = float((tmp.loc[tmp["decile"] == 10, "fwd_ret20"] > univ_med).mean()) if (tmp["decile"] == 10).any() else np.nan
            daily_rows.append(
                {
                    "date": pd.Timestamp(dt).strftime("%Y-%m-%d"),
                    "split": split,
                    "model": model,
                    "n": int(len(sub)),
                    "rank_ic": ic,
                    "top_hit_rate": top_hit,
                    "top_minus_bottom": float(d10 - d1) if pd.notna(d10) and pd.notna(d1) else np.nan,
                    "year": int(pd.Timestamp(dt).year),
                }
            )
            for dcl, gdec in tmp.groupby("decile"):
                if pd.isna(dcl):
                    continue
                decile_acc.append(
                    {
                        "split": split,
                        "model": model,
                        "decile": int(dcl),
                        "fwd_ret20": float(gdec["fwd_ret20"].mean()),
                        "universe_mean": float(tmp["fwd_ret20"].mean()),
                    }
                )

    daily = pd.DataFrame(daily_rows)
    daily[["date", "split", "model", "n", "rank_ic", "top_hit_rate"]].to_csv(OUT_DIR / "stock_daily_ic.csv", index=False)

    metric_rows = []
    for model in MODELS:
        for split in ("train", "valid", "oos", "holdout"):
            sl = daily[(daily["model"] == model) & (daily["split"] == split)]
            ev = summarize_split(sl)
            metric_rows.append({"model": model, "split": split, **ev})
    met = pd.DataFrame(metric_rows)
    # 相对最佳单因子基线
    single = ("rev5", "mom20", "size")
    deltas = []
    for rec in met.itertuples(index=False):
        base = met[(met["split"] == rec.split) & (met["model"].isin(single))]["mean_rank_ic"]
        best = float(base.max()) if len(base) else np.nan
        delta = rec.mean_rank_ic - best if np.isfinite(rec.mean_rank_ic) and np.isfinite(best) else np.nan
        deltas.append(delta)
    met["delta_ic_vs_best_baseline"] = deltas
    met.to_csv(OUT_DIR / "stock_metrics.csv", index=False)

    dec = pd.DataFrame(decile_acc)
    decile = (
        dec.groupby(["split", "model", "decile"], as_index=False)
        .agg(mean_fwd_ret20=("fwd_ret20", "mean"), universe_mean=("universe_mean", "mean"))
    )
    decile["excess_vs_universe"] = decile["mean_fwd_ret20"] - decile["universe_mean"]
    decile.drop(columns=["universe_mean"]).to_csv(OUT_DIR / "stock_decile.csv", index=False)

    seg_rows = []
    for year in list(range(2017, 2025)) + ["holdout"]:
        for model in MODELS:
            if year == "holdout":
                sl = daily[(daily["model"] == model) & (daily["split"] == "holdout")]
            else:
                sl = daily[(daily["model"] == model) & (daily["year"] == year) & (daily["split"] == "oos")]
            ev = summarize_split(sl)
            seg_rows.append(
                {
                    "year": year,
                    "model": model,
                    "mean_rank_ic": ev["mean_rank_ic"],
                    "top_minus_bottom": ev["top_minus_bottom"],
                    "n_days": ev["n_days"],
                }
            )
    pd.DataFrame(seg_rows).to_csv(OUT_DIR / "stock_time_segments.csv", index=False)

    qa = {
        "paper": "NO",
        "live": "NO",
        "codes_mapped": len(codes),
        "holdout_rows": int((ranked["split"] == "holdout").sum()),
        "holdout_days": int(ranked.loc[ranked["split"] == "holdout", "date"].nunique()),
        "train_rows": int((ranked["split"] == "train").sum()),
        "oos_rows": int((ranked["split"] == "oos").sum()),
        "train_pos_rate_y_rel20": pos_rate,
        **qa_counts,
        **{f"missing_rate_{k}": v for k, v in miss.items()},
    }
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(OUT_DIR / "stock_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps({"package": "Stock_CS_Direction_T3_v1", "paper": "NO", "live": "NO", "forward_untouched": True}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(met[met["split"] == "oos"].to_string(index=False))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
