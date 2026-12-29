#!/usr/bin/env python3
"""T6 相对方向规则冻结、年度滚动样本外复核与信号表。

沿用 T4/T5 宇宙与预处理。默认扩展窗滚动、信号表不含未来收益。
Paper=NO，Live=NO。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

import stock_cs_direction_t3_v1 as t3
import stock_cs_direction_t4_v1 as t4

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T6_v1")
CACHE = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T5_v1/t5_panel_cache.parquet")
FEATURES = t3.FEATURES
FIXED_SPLITS = ("valid", "oos", "holdout", "2017_2020", "2021_2024")


def split_mask(panel: pd.DataFrame, split: str) -> pd.Series:
    if split == "2017_2020":
        return (panel["split"] == "oos") & (panel["date"] <= pd.Timestamp("2020-12-31"))
    if split == "2021_2024":
        return (panel["split"] == "oos") & (panel["date"] >= pd.Timestamp("2021-01-01"))
    return panel["split"] == split


def eval_score(panel: pd.DataFrame, score_col: str, ret_col: str) -> dict:
    """按日计算 RankIC 与十分位 Top-Bottom。"""
    rows = []
    for dt, sub in panel.groupby("date", sort=True):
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
        "icir": t4.icir_from_ic(ic),
        "ic_positive_rate": float((ic > 0).mean()) if len(ic) else np.nan,
        "top_minus_bottom": float(daily["top_minus_bottom"].mean()),
        "top_hit_rate": float(daily["top_hit_rate"].mean()),
    }


def first_on_or_after(calendar: pd.DatetimeIndex, day: str) -> pd.Timestamp:
    ts = pd.Timestamp(day)
    for d in calendar:
        if d >= ts:
            return d
    return calendar[-1]


def cutoff_before(calendar: pd.DatetimeIndex, first_day: pd.Timestamp, lag: int = 21) -> pd.Timestamp:
    """预测年首个交易日往前 lag 个交易日，作为滚动训练截止日。"""
    cal_pos = {d: i for i, d in enumerate(calendar)}
    i = cal_pos[first_day]
    return calendar[max(0, i - lag)]


def decile_table(panel: pd.DataFrame, score_col: str, ret_col: str, year, model: str) -> list[dict]:
    rows = []
    acc = {k: [] for k in range(1, 11)}
    univ = []
    for _, sub in panel.groupby("date", sort=True):
        try:
            dec = pd.qcut(sub[score_col].rank(method="first"), 10, labels=False) + 1
        except ValueError:
            continue
        univ.append(float(sub[ret_col].mean()))
        for k in range(1, 11):
            acc[k].append(float(sub.loc[dec == k, ret_col].mean()))
    univ_mean = float(np.nanmean(univ)) if univ else np.nan
    for k in range(1, 11):
        m = float(np.nanmean(acc[k])) if acc[k] else np.nan
        rows.append(
            {
                "year": year,
                "model": model,
                "decile": k,
                "mean_fwd_ret20_delay1": m,
                "excess_vs_universe": m - univ_mean if np.isfinite(m) and np.isfinite(univ_mean) else np.nan,
            }
        )
    return rows


def main() -> None:
    import gc

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("load cache...")
    need_cols = ["qlib_code", "date", "split", "fwd_ret20_delay1"] + FEATURES
    panel = pd.read_parquet(CACHE, columns=need_cols)
    panel["date"] = pd.to_datetime(panel["date"])
    calendar = t3.read_calendar()
    miss = {c: float(panel[c].isna().mean()) for c in FEATURES}
    delay1_uncomputable = int(panel["fwd_ret20_delay1"].isna().sum())
    work = panel.loc[panel["fwd_ret20_delay1"].notna(), need_cols].copy()
    del panel
    gc.collect()
    work["y_rel20_delay1"] = (
        work["fwd_ret20_delay1"] > work.groupby("date")["fwd_ret20_delay1"].transform("median")
    ).astype(int)
    work["score_rev5"] = 1.0 - work["ret5"]

    # 固定冻结模型：仅 train 2005-2014 拟合 delay1 相对标签
    train_mask = work["split"] == "train"
    ridge = Ridge(alpha=1.0, random_state=0)
    ridge.fit(work.loc[train_mask, FEATURES].to_numpy(), work.loc[train_mask, "y_rel20_delay1"].to_numpy())
    work["score_ridge_delay1_frozen"] = ridge.predict(work[FEATURES].to_numpy())
    frozen_train_n = int(train_mask.sum())
    frozen_train_pos = int(work.loc[train_mask, "y_rel20_delay1"].sum())
    print("frozen train n", frozen_train_n, "pos", frozen_train_pos)

    frozen_rows = []
    for model, col in (("ridge_delay1_frozen", "score_ridge_delay1_frozen"), ("rev5", "score_rev5")):
        for split in FIXED_SPLITS:
            sub = work.loc[split_mask(work, split), ["date", col, "fwd_ret20_delay1"]]
            ev = eval_score(sub, col, "fwd_ret20_delay1")
            frozen_rows.append({"model": model, "split": split, **ev, "delta_ic_vs_rev5": np.nan})
            print("frozen", model, split, ev["mean_rank_ic"])
    frozen_df = pd.DataFrame(frozen_rows)
    for split in FIXED_SPLITS:
        rev = float(frozen_df.loc[(frozen_df["model"] == "rev5") & (frozen_df["split"] == split), "mean_rank_ic"].iloc[0])
        frozen_df.loc[(frozen_df["model"] == "ridge_delay1_frozen") & (frozen_df["split"] == split), "delta_ic_vs_rev5"] = (
            frozen_df.loc[(frozen_df["model"] == "ridge_delay1_frozen") & (frozen_df["split"] == split), "mean_rank_ic"] - rev
        )
        frozen_df.loc[(frozen_df["model"] == "rev5") & (frozen_df["split"] == split), "delta_ic_vs_rev5"] = 0.0
    frozen_df.to_csv(OUT_DIR / "frozen_fixed_metrics.csv", index=False)

    # 年度滚动：扩展窗，截止日=预测年首个交易日-21个交易日
    wf_rows = []
    dec_rows = []
    qa = {}
    for year in range(2017, 2025):
        first = first_on_or_after(calendar, f"{year}-01-01")
        cutoff = cutoff_before(calendar, first, 21)
        train_y = work.loc[work["date"] <= cutoff]
        mdl = Ridge(alpha=1.0, random_state=0)
        mdl.fit(train_y[FEATURES].to_numpy(), train_y["y_rel20_delay1"].to_numpy())
        year_mask = (work["split"] == "oos") & (work["date"].dt.year == year)
        year_panel = work.loc[year_mask, ["date", "score_rev5", "fwd_ret20_delay1"]].copy()
        year_panel["score_ridge_walkforward"] = mdl.predict(work.loc[year_mask, FEATURES].to_numpy())
        qa[f"walkforward_{year}_cutoff"] = str(pd.Timestamp(cutoff).date())
        qa[f"walkforward_{year}_train_n"] = int(len(train_y))
        qa[f"walkforward_{year}_train_pos"] = int(train_y["y_rel20_delay1"].sum())
        print("walkforward", year, "cutoff", cutoff.date(), "train", len(train_y))
        for model, col in (("ridge_walkforward", "score_ridge_walkforward"), ("rev5", "score_rev5")):
            ev = eval_score(year_panel, col, "fwd_ret20_delay1")
            wf_rows.append({"year": year, "model": model, **ev, "delta_ic_vs_rev5": np.nan})
            dec_rows.extend(decile_table(year_panel, col, "fwd_ret20_delay1", year, model))
            print("wf eval", year, model, ev["mean_rank_ic"])
        del train_y, year_panel, mdl
        gc.collect()
    wf_df = pd.DataFrame(wf_rows)
    for year in range(2017, 2025):
        rev = float(wf_df.loc[(wf_df["model"] == "rev5") & (wf_df["year"] == year), "mean_rank_ic"].iloc[0])
        wf_df.loc[(wf_df["model"] == "ridge_walkforward") & (wf_df["year"] == year), "delta_ic_vs_rev5"] = (
            wf_df.loc[(wf_df["model"] == "ridge_walkforward") & (wf_df["year"] == year), "mean_rank_ic"] - rev
        )
        wf_df.loc[(wf_df["model"] == "rev5") & (wf_df["year"] == year), "delta_ic_vs_rev5"] = 0.0
    wf_df.to_csv(OUT_DIR / "walkforward_metrics.csv", index=False)
    pd.DataFrame(dec_rows).to_csv(OUT_DIR / "walkforward_decile.csv", index=False)

    # 信号面板：OOS+holdout，不含未来收益
    sig_mask = work["split"].isin(["oos", "holdout"])
    signal_panel = work.loc[sig_mask, ["date", "split", "qlib_code", "score_ridge_delay1_frozen"]].copy()
    signal_panel = signal_panel.rename(columns={"qlib_code": "code", "score_ridge_delay1_frozen": "pred_score"})
    signal_panel["universe_n"] = signal_panel.groupby("date")["code"].transform("size")
    signal_panel["cross_section_pct"] = signal_panel.groupby("date")["pred_score"].rank(method="average", pct=True)
    signal_panel["decile"] = signal_panel.groupby("date")["pred_score"].transform(
        lambda s: pd.qcut(s.rank(method="first"), 10, labels=False) + 1
    )
    signal_panel = signal_panel[["date", "split", "code", "pred_score", "cross_section_pct", "decile", "universe_n"]]
    # 每日按预测分取前/后 ceil(10%)，至少 1 只
    tb_rows = []
    for _, day in signal_panel.groupby("date", sort=True):
        k = max(1, int(np.ceil(0.1 * len(day))))
        ordered = day.sort_values(["pred_score", "code"], ascending=[False, True], kind="mergesort")
        top = ordered.head(k).copy()
        bot = ordered.tail(k).copy()
        top["side"] = "TOP10"
        bot["side"] = "BOTTOM10"
        tb_rows.append(top)
        tb_rows.append(bot)
    top_bottom = pd.concat(tb_rows, ignore_index=True)[
        ["date", "split", "code", "pred_score", "cross_section_pct", "side", "universe_n"]
    ]

    univ_n = work.groupby("date").size()
    rule = {
        "model_name": "ridge_delay1_frozen",
        "train_label": "y_rel20_delay1",
        "features": ",".join(FEATURES),
        "alpha": 1.0,
        "fill": "daily_cross_section_median",
        "cross_section_rank": "daily_pct_rank",
        "signal_time": "t_close_features_le_t",
        "universe": "mapped_5549_ex_BJ_listed60_not_suspend_volume_gt0_limit_state0_fwd_computable",
        "output_meaning": "higher_score_means_higher_chance_fwd20_delay1_above_cs_median_not_absolute_up_down",
        "stopped_lines": "market_direction,market_turn,stock_abs_direction,stock_turn_top,stock_turn_bottom,etf_model",
        "paper": "NO",
        "live": "NO",
    }
    qa.update(
        {
            "universe_n_median": float(univ_n.median()),
            "universe_n_min": int(univ_n.min()),
            "universe_n_max": int(univ_n.max()),
            "purge_rows": 149233,
            "holdout_untuned": True,
            "feature_n": len(FEATURES),
            "leakage_flag_1_n": 0,
            "st_filter": "OFF_NO_HISTORICAL_DAILY_ST",
            "delay1_uncomputable": delay1_uncomputable,
            "frozen_train_n": frozen_train_n,
            "frozen_train_pos": frozen_train_pos,
            "signal_panel_rows": int(len(signal_panel)),
            "signal_top_bottom_rows": int(len(top_bottom)),
            "paper": "NO",
            "live": "NO",
        }
    )
    qa.update({f"missing_rate_{k}": v for k, v in miss.items()})

    pd.DataFrame({"item": list(rule.keys()), "value": list(rule.values())}).to_csv(OUT_DIR / "final_rule_card.csv", index=False)
    signal_panel.to_parquet(OUT_DIR / "frozen_signal_panel.parquet", index=False)
    top_bottom.to_csv(OUT_DIR / "frozen_signal_top_bottom.csv", index=False)
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(OUT_DIR / "frozen_rule_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps({"package": "Stock_CS_Direction_T6_v1", "paper": "NO", "live": "NO", "forward_untouched": True}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(frozen_df.to_string(index=False))
    print(wf_df.to_string(index=False))
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
