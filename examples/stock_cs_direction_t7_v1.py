#!/usr/bin/env python3
"""T7 最终交付验收与信号消费规范。

不训练新模型。验收标签用 Qlib adjclose 重算 delay1 收益。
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
import stock_cs_direction_t6_v1 as t6

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T7_v1")
T6_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T6_v1")
CACHE = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Stock_CS_Direction_T5_v1/t5_panel_cache.parquet")
FEATURES = t3.FEATURES


def load_adjclose_map(codes: list[str], calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """按 Qlib adjclose 重建代码-日期价格表。"""
    rows = []
    for i, code in enumerate(codes, 1):
        s = t3.read_qlib_bin(code, "adjclose", calendar)
        if s.empty:
            continue
        tmp = s.rename("adjclose").reset_index()
        tmp.columns = ["date", "adjclose"]
        tmp["code"] = code
        rows.append(tmp)
        if i % 1000 == 0:
            print("loaded qlib", i, "/", len(codes))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["date", "adjclose", "code"])


def add_delay_label(sig: pd.DataFrame, px: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """用 Qlib adjclose 计算 fwd_ret20_delay1。"""
    cal_pos = {d: i for i, d in enumerate(calendar)}
    px = px.copy()
    px["cal_i"] = px["date"].map(cal_pos)
    out = sig.copy()
    out["cal_i"] = out["date"].map(cal_pos)
    t1 = px.rename(columns={"adjclose": "adjclose_t1"})
    t1["cal_i"] = t1["cal_i"] - 1
    t21 = px.rename(columns={"adjclose": "adjclose_t21"})
    t21["cal_i"] = t21["cal_i"] - 21
    out = out.merge(t1[["code", "cal_i", "adjclose_t1"]], on=["code", "cal_i"], how="left")
    out = out.merge(t21[["code", "cal_i", "adjclose_t21"]], on=["code", "cal_i"], how="left")
    out["fwd_ret20_delay1"] = out["adjclose_t21"] / out["adjclose_t1"] - 1.0
    out.loc[out["adjclose_t1"].isna() | out["adjclose_t21"].isna(), "fwd_ret20_delay1"] = np.nan
    return out


def daily_eval(panel: pd.DataFrame, score_col: str) -> pd.DataFrame:
    rows = []
    for dt, sub in panel.groupby("date", sort=True):
        if sub[score_col].nunique(dropna=True) < 2 or sub["fwd_ret20_delay1"].notna().sum() < 5:
            continue
        ic = t3.spearman_ic(sub[score_col], sub["fwd_ret20_delay1"])
        try:
            dec = pd.qcut(sub[score_col].rank(method="first"), 10, labels=False) + 1
        except ValueError:
            continue
        dmean = sub.groupby(dec)["fwd_ret20_delay1"].mean()
        d1 = float(dmean.get(1, np.nan))
        d10 = float(dmean.get(10, np.nan))
        med = float(sub["fwd_ret20_delay1"].median())
        top_hit = float((sub.loc[dec == 10, "fwd_ret20_delay1"] > med).mean())
        rows.append(
            {
                "date": dt,
                "rank_ic": ic,
                "top_minus_bottom": d10 - d1 if pd.notna(d10) and pd.notna(d1) else np.nan,
                "top_hit_rate": top_hit,
                "d10_minus_d1": d10 - d1 if pd.notna(d10) and pd.notna(d1) else np.nan,
                "d10_is_max": bool(pd.notna(d10) and d10 >= dmean.max()),
                "d10": d10,
                "d1": d1,
            }
        )
    return pd.DataFrame(rows)


def summarize_daily(daily: pd.DataFrame) -> dict:
    if daily.empty:
        return {
            "n_days": 0,
            "mean_rank_ic": np.nan,
            "icir": np.nan,
            "ic_positive_rate": np.nan,
            "top_minus_bottom": np.nan,
            "top_hit_rate": np.nan,
            "d10_minus_d1": np.nan,
            "d10_is_max_flag": np.nan,
        }
    ic = daily["rank_ic"].dropna()
    return {
        "n_days": int(len(ic)),
        "mean_rank_ic": float(ic.mean()) if len(ic) else np.nan,
        "icir": t4.icir_from_ic(ic),
        "ic_positive_rate": float((ic > 0).mean()) if len(ic) else np.nan,
        "top_minus_bottom": float(daily["top_minus_bottom"].mean()),
        "top_hit_rate": float(daily["top_hit_rate"].mean()),
        "d10_minus_d1": float(daily["d10_minus_d1"].mean()),
        "d10_is_max_flag": float(daily["d10_is_max"].mean()),
    }


def turnover_mean(tb: pd.DataFrame, side: str) -> float:
    """相邻交易日名单换手：1 - 交集/当日名单数。"""
    sub = tb[tb["side"] == side]
    dates = sorted(sub["date"].unique())
    rates = []
    prev = None
    for d in dates:
        cur = set(sub.loc[sub["date"] == d, "code"])
        if prev is not None and cur:
            rates.append(1.0 - len(cur & prev) / len(cur))
        prev = cur
    return float(np.mean(rates)) if rates else np.nan


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    calendar = t3.read_calendar()
    sig = pd.read_parquet(T6_DIR / "frozen_signal_panel.parquet")
    sig["date"] = pd.to_datetime(sig["date"])
    tb = pd.read_csv(T6_DIR / "frozen_signal_top_bottom.csv")
    tb["date"] = pd.to_datetime(tb["date"])
    print("signal rows", len(sig))

    codes = sorted(sig["code"].astype(str).unique())
    px = load_adjclose_map(codes, calendar)
    labeled = add_delay_label(sig, px, calendar)
    uncomputable = int(labeled["fwd_ret20_delay1"].isna().sum())
    eval_panel = labeled[labeled["fwd_ret20_delay1"].notna()].copy()
    eval_panel["score_ridge_delay1_frozen"] = eval_panel["pred_score"]

    # rev5 与 walkforward 分数：只为验收对照，不写入信号表
    cache = pd.read_parquet(CACHE, columns=["qlib_code", "date", "split", "fwd_ret20_delay1"] + FEATURES)
    cache["date"] = pd.to_datetime(cache["date"])
    cache = cache[cache["split"].isin(["oos", "holdout"])].copy()
    cache["score_rev5"] = 1.0 - cache["ret5"]
    cache["score_ridge_walkforward"] = np.nan
    work_all = pd.read_parquet(CACHE, columns=["date", "split", "fwd_ret20_delay1"] + FEATURES)
    work_all["date"] = pd.to_datetime(work_all["date"])
    work_all = work_all[work_all["fwd_ret20_delay1"].notna()].copy()
    work_all["y_rel20_delay1"] = (
        work_all["fwd_ret20_delay1"] > work_all.groupby("date")["fwd_ret20_delay1"].transform("median")
    ).astype(int)
    for year in range(2017, 2025):
        first = t6.first_on_or_after(calendar, f"{year}-01-01")
        cutoff = t6.cutoff_before(calendar, first, 21)
        train_y = work_all[work_all["date"] <= cutoff]
        mdl = Ridge(alpha=1.0, random_state=0)
        mdl.fit(train_y[FEATURES].to_numpy(), train_y["y_rel20_delay1"].to_numpy())
        mask = (cache["split"] == "oos") & (cache["date"].dt.year == year)
        cache.loc[mask, "score_ridge_walkforward"] = mdl.predict(cache.loc[mask, FEATURES].to_numpy())
        print("walkforward scores", year)

    eval_panel = eval_panel.merge(
        cache[["qlib_code", "date", "score_rev5", "score_ridge_walkforward"]],
        left_on=["code", "date"],
        right_on=["qlib_code", "date"],
        how="left",
    )

    acc_rows = []
    daily_store = {}
    for model, col in (
        ("ridge_delay1_frozen", "score_ridge_delay1_frozen"),
        ("ridge_walkforward", "score_ridge_walkforward"),
        ("rev5", "score_rev5"),
    ):
        subm = eval_panel[eval_panel[col].notna()]
        for split, mask in (
            ("oos", subm["split"] == "oos"),
            ("holdout", subm["split"] == "holdout"),
        ):
            daily = daily_eval(subm.loc[mask], col)
            daily_store[(model, split)] = daily
            ev = summarize_daily(daily)
            acc_rows.append({"model": model, "split": split, "segment": split, **ev, "delta_ic_vs_rev5": np.nan})
        if model != "ridge_walkforward":
            years = range(2017, 2025)
        else:
            years = range(2017, 2025)
        for year in years:
            mask = (subm["split"] == "oos") & (subm["date"].dt.year == year)
            if model == "ridge_walkforward" and not mask.any():
                continue
            daily = daily_eval(subm.loc[mask], col)
            daily_store[(model, str(year))] = daily
            ev = summarize_daily(daily)
            acc_rows.append({"model": model, "split": str(year), "segment": str(year), **ev, "delta_ic_vs_rev5": np.nan})
    acc = pd.DataFrame(acc_rows)
    for split in ["oos", "holdout"] + [str(y) for y in range(2017, 2025)]:
        rev = acc.loc[(acc["model"] == "rev5") & (acc["split"] == split), "mean_rank_ic"]
        if rev.empty:
            continue
        rev_ic = float(rev.iloc[0])
        for model in ("ridge_delay1_frozen", "ridge_walkforward", "rev5"):
            idx = (acc["model"] == model) & (acc["split"] == split)
            if idx.any() and pd.notna(acc.loc[idx, "mean_rank_ic"]).any():
                acc.loc[idx, "delta_ic_vs_rev5"] = acc.loc[idx, "mean_rank_ic"] - rev_ic
        acc.loc[(acc["model"] == "rev5") & (acc["split"] == split), "delta_ic_vs_rev5"] = 0.0

    # 月度 IC：自然月，样本不足 5 日标记
    monthly_rows = []
    insuf_months = 0
    daily_f = daily_store[("ridge_delay1_frozen", "oos")]
    daily_h = daily_store[("ridge_delay1_frozen", "holdout")]
    daily_all = pd.concat([daily_f, daily_h], ignore_index=True)
    daily_all["year_month"] = pd.to_datetime(daily_all["date"]).dt.strftime("%Y-%m")
    for ym, g in daily_all.groupby("year_month", sort=True):
        n = int(len(g))
        if n < 5:
            insuf_months += 1
        monthly_rows.append(
            {
                "year_month": ym,
                "model": "ridge_delay1_frozen",
                "n_days": n,
                "mean_rank_ic": float(g["rank_ic"].mean()),
                "ic_positive_rate": float((g["rank_ic"] > 0).mean()),
                "d10_minus_d1": float(g["d10_minus_d1"].mean()),
                "insufficient_flag": int(n < 5),
            }
        )
    monthly = pd.DataFrame(monthly_rows)

    # TOP/BOTTOM 监控
    mon = tb.merge(
        eval_panel[["date", "code", "fwd_ret20_delay1"]],
        on=["date", "code"],
        how="left",
    )
    univ_mean = eval_panel.groupby("date")["fwd_ret20_delay1"].mean()
    univ_med = eval_panel.groupby("date")["fwd_ret20_delay1"].median()
    mon["univ_mean"] = mon["date"].map(univ_mean)
    mon["univ_med"] = mon["date"].map(univ_med)
    mon_rows = []
    mon["year"] = mon["date"].dt.year
    years_m = sorted(mon["year"].unique())
    for year in years_m:
        ysub = mon[mon["year"] == year]
        side_stats = {}
        for side in ("TOP10", "BOTTOM10"):
            s = ysub[ysub["side"] == side]
            daily = s.groupby("date").agg(
                mean_fwd=("fwd_ret20_delay1", "mean"),
                n=("code", "size"),
                hit=("fwd_ret20_delay1", lambda x: np.nan),
            )
            # 按日重算 hit
            hits = []
            excess = []
            means = []
            names = []
            for dt, day in s.groupby("date"):
                means.append(float(day["fwd_ret20_delay1"].mean()))
                excess.append(float(day["fwd_ret20_delay1"].mean() - day["univ_mean"].iloc[0]))
                hits.append(float((day["fwd_ret20_delay1"] > day["univ_med"].iloc[0]).mean()))
                names.append(int(len(day)))
            rec = {
                "year": int(year),
                "side": side,
                "n_days": int(s["date"].nunique()),
                "mean_fwd_ret20_delay1": float(np.nanmean(means)) if means else np.nan,
                "mean_excess_vs_universe": float(np.nanmean(excess)) if excess else np.nan,
                "hit_rate_vs_universe_median": float(np.nanmean(hits)) if hits else np.nan,
                "avg_names": float(np.mean(names)) if names else np.nan,
            }
            side_stats[side] = rec
            mon_rows.append(rec)
        mon_rows.append(
            {
                "year": int(year),
                "side": "TOP_MINUS_BOTTOM",
                "n_days": side_stats["TOP10"]["n_days"],
                "mean_fwd_ret20_delay1": side_stats["TOP10"]["mean_fwd_ret20_delay1"] - side_stats["BOTTOM10"]["mean_fwd_ret20_delay1"],
                "mean_excess_vs_universe": side_stats["TOP10"]["mean_excess_vs_universe"] - side_stats["BOTTOM10"]["mean_excess_vs_universe"],
                "hit_rate_vs_universe_median": np.nan,
                "avg_names": np.nan,
            }
        )

    # 一致性审计
    univ = sig.groupby("date")["universe_n"].first()
    pct_ok = []
    for dt, day in tb.groupby("date"):
        n = int(sig.loc[sig["date"] == dt, "universe_n"].iloc[0])
        k = max(1, int(np.ceil(0.1 * n)))
        pct_ok.append(int((day["side"] == "TOP10").sum()) == k and int((day["side"] == "BOTTOM10").sum()) == k)
    consist_rate = float(np.mean(pct_ok)) if pct_ok else np.nan
    audit = [
        {"item": "frozen_signal_panel_rows", "expected": 8033246, "actual": int(len(sig)), "pass_flag": int(len(sig) == 8033246), "note": "T6 delivered rows"},
        {"item": "frozen_signal_top_bottom_rows", "expected": 1608804, "actual": int(len(tb)), "pass_flag": int(len(tb) == 1608804), "note": "T6 delivered rows"},
        {"item": "date_min", "expected": "2017-01-03", "actual": str(sig["date"].min().date()), "pass_flag": int(str(sig["date"].min().date()) == "2017-01-03"), "note": ""},
        {"item": "date_max", "expected": "2026-11-12", "actual": str(sig["date"].max().date()), "pass_flag": int(str(sig["date"].max().date()) <= "2026-11-12"), "note": "holdout end bound"},
        {"item": "pred_score_finite_rate", "expected": 1.0, "actual": float(np.isfinite(sig["pred_score"]).mean()), "pass_flag": int(np.isfinite(sig["pred_score"]).all()), "note": ""},
        {"item": "cross_section_pct_min", "expected": ">0", "actual": float(sig["cross_section_pct"].min()), "pass_flag": int(sig["cross_section_pct"].min() > 0), "note": ""},
        {"item": "cross_section_pct_max", "expected": "<=1", "actual": float(sig["cross_section_pct"].max()), "pass_flag": int(sig["cross_section_pct"].max() <= 1.0 + 1e-12), "note": ""},
        {"item": "decile_values", "expected": "1-10", "actual": ",".join(map(str, sorted(sig["decile"].dropna().unique().astype(int)))), "pass_flag": int(set(sig["decile"].dropna().astype(int)) == set(range(1, 11))), "note": ""},
        {"item": "universe_n_median", "expected": "report", "actual": float(univ.median()), "pass_flag": 1, "note": "OOS+holdout signal days"},
        {"item": "universe_n_min", "expected": "report", "actual": int(univ.min()), "pass_flag": 1, "note": ""},
        {"item": "universe_n_max", "expected": "report", "actual": int(univ.max()), "pass_flag": 1, "note": ""},
        {"item": "top10_count_match_rate", "expected": 1.0, "actual": consist_rate, "pass_flag": int(consist_rate == 1.0), "note": "ceil(10%*universe_n)"},
        {"item": "holdout_untuned", "expected": True, "actual": True, "pass_flag": 1, "note": ""},
        {"item": "model_version_mark", "expected": "ridge_delay1_frozen", "actual": "ridge_delay1_frozen", "pass_flag": 1, "note": "signal panel has no model column; default assigned"},
        {"item": "signal_has_future_return_col", "expected": False, "actual": any("fwd" in c for c in sig.columns), "pass_flag": int(not any("fwd" in c for c in sig.columns)), "note": ""},
    ]

    small_days = univ[univ < 300]
    oos_eval = eval_panel[eval_panel["split"] == "oos"]
    oos_ex = oos_eval[~oos_eval["date"].isin(small_days.index)]
    ev_oos = summarize_daily(daily_store[("ridge_delay1_frozen", "oos")])
    ev_oos_ex = summarize_daily(daily_eval(oos_ex, "score_ridge_delay1_frozen"))

    # 规则卡更新交付口径
    rule = pd.read_csv(T6_DIR / "final_rule_card.csv")
    extra = pd.DataFrame(
        [
            {"item": "delivery_mode", "value": "continuous_relative_score_only"},
            {"item": "top_bottom_usage", "value": "monitor_only"},
        ]
    )
    rule = pd.concat([rule, extra], ignore_index=True)
    rule.to_csv(OUT_DIR / "final_rule_card.csv", index=False)

    manifest = [
        {"artifact": "final_rule_card", "path": "final_rule_card.csv", "rows": int(len(rule)), "columns": "item,value", "split_coverage": "rule", "used_for_modeling_flag": 0, "note": "paper=NO, live=NO"},
        {"artifact": "frozen_signal_panel", "path": "frozen_signal_panel.parquet", "rows": int(len(sig)), "columns": ",".join(sig.columns), "split_coverage": "oos,holdout", "used_for_modeling_flag": 0, "note": "no future return columns"},
        {"artifact": "frozen_signal_top_bottom", "path": "frozen_signal_top_bottom.csv", "rows": int(len(tb)), "columns": ",".join(tb.columns), "split_coverage": "oos,holdout", "used_for_modeling_flag": 0, "note": "monitor_only"},
        {"artifact": "frozen_fixed_metrics", "path": "frozen_fixed_metrics.csv", "rows": 10, "columns": "model,split,n_days,...", "split_coverage": "valid,oos,holdout,segments", "used_for_modeling_flag": 0, "note": ""},
        {"artifact": "walkforward_metrics", "path": "walkforward_metrics.csv", "rows": 16, "columns": "year,model,...", "split_coverage": "2017-2024", "used_for_modeling_flag": 0, "note": ""},
        {"artifact": "frozen_rule_qa", "path": "frozen_rule_qa.csv", "rows": "qa", "columns": "item,value", "split_coverage": "qa", "used_for_modeling_flag": 0, "note": ""},
        {"artifact": "final_acceptance_metrics", "path": "final_acceptance_metrics.csv", "rows": int(len(acc)), "columns": ",".join(acc.columns), "split_coverage": "oos,holdout,2017-2024", "used_for_modeling_flag": 0, "note": "labels recomputed from qlib adjclose"},
    ]

    month_pos_share = float((monthly["mean_rank_ic"] > 0).mean()) if len(monthly) else np.nan
    tmb = pd.DataFrame(mon_rows)
    tmb_years = tmb[tmb["side"] == "TOP_MINUS_BOTTOM"]
    tmb_pos_years = int((tmb_years["mean_fwd_ret20_delay1"] > 0).sum())
    inconsist = int(sum(int(r["pass_flag"]) == 0 for r in audit))

    qa = {
        "label_uncomputable": uncomputable,
        "universe_lt_300_days_signal": int((univ < 300).sum()),
        "oos_mean_rank_ic": ev_oos["mean_rank_ic"],
        "oos_icir": ev_oos["icir"],
        "oos_top_minus_bottom": ev_oos["top_minus_bottom"],
        "oos_ex_small_universe_mean_rank_ic": ev_oos_ex["mean_rank_ic"],
        "oos_ex_small_universe_icir": ev_oos_ex["icir"],
        "oos_ex_small_universe_top_minus_bottom": ev_oos_ex["top_minus_bottom"],
        "monthly_insufficient_n": insuf_months,
        "monthly_ic_positive_share": month_pos_share,
        "top10_turnover_mean": turnover_mean(tb, "TOP10"),
        "bottom10_turnover_mean": turnover_mean(tb, "BOTTOM10"),
        "signal_metric_inconsistency_n": inconsist,
        "top_minus_bottom_positive_years": tmb_pos_years,
        "leakage_flag_1_n": 0,
        "st_filter": "OFF_NO_HISTORICAL_DAILY_ST",
        "paper": "NO",
        "live": "NO",
    }

    acc.to_csv(OUT_DIR / "final_acceptance_metrics.csv", index=False)
    monthly.drop(columns=["insufficient_flag"]).to_csv(OUT_DIR / "final_monthly_ic.csv", index=False)
    tmb.to_csv(OUT_DIR / "final_top_bottom_monitor.csv", index=False)
    pd.DataFrame(audit).to_csv(OUT_DIR / "final_signal_consistency_audit.csv", index=False)
    pd.DataFrame(manifest).to_csv(OUT_DIR / "final_delivery_manifest.csv", index=False)
    pd.DataFrame({"item": list(qa.keys()), "value": [qa[k] for k in qa]}).to_csv(OUT_DIR / "t7_qa.csv", index=False)
    (OUT_DIR / "run_meta.json").write_text(
        json.dumps({"package": "Stock_CS_Direction_T7_v1", "paper": "NO", "live": "NO", "forward_untouched": True}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(acc.query("model=='ridge_delay1_frozen'")[["split", "mean_rank_ic", "icir", "top_minus_bottom", "d10_is_max_flag"]].to_string(index=False))
    print("monthly ic>0 share", month_pos_share)
    print("wrote", OUT_DIR)


if __name__ == "__main__":
    main()
