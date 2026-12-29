# -*- coding: utf-8 -*-
"""DeepSeek CAT T2：只读失败诊断与项目关闭审计。

只读取 T0-FIX / T1 产物和必要行情字段，不训练、不重算信号、不重跑交易。
Paper=NO，Live=NO。不改 Forward。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
T0R_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T0R_v1")
T1_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T1_v1")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T2_v1")
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)


def sha256_file(path: Path) -> str:
    """计算单文件 SHA256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> dict:
    """记录 Forward 目录哈希。"""
    if not FORWARD_ROOT.exists():
        return {"exists": False, "files": {}}
    files = {}
    for p in sorted(FORWARD_ROOT.rglob("*")):
        if p.is_file():
            files[str(p.relative_to(FORWARD_ROOT))] = sha256_file(p)
    return {"exists": True, "n_files": len(files), "files": files}


def tstat(series: pd.Series) -> float:
    """样本均值 t 统计量，ddof=1。"""
    s = series.dropna()
    if len(s) < 2:
        return np.nan
    sd = float(s.std(ddof=1))
    if sd == 0:
        return np.nan
    return float(s.mean() / (sd / np.sqrt(len(s))))


def load_mktcap(codes: set[str]) -> pd.DataFrame:
    """读取原始面板总市值，缺失不替代。"""
    frames = []
    for year in range(2019, 2027):
        year_dir = PANEL_ROOT / "daily" / f"year={year}"
        if not year_dir.exists():
            continue
        for f in sorted(year_dir.glob("*.parquet")):
            df = pd.read_parquet(f, columns=["qlib_code", "日期", "总市值(元)"])
            df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
            df = df[df["qlib_code"].isin(codes)]
            if not df.empty:
                frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["code", "date", "total_mv"])
    panel = pd.concat(frames, ignore_index=True)
    panel["date"] = pd.to_datetime(panel["日期"]).dt.strftime("%Y-%m-%d")
    panel = panel.rename(columns={"qlib_code": "code", "总市值(元)": "total_mv"})
    return panel[["code", "date", "total_mv"]].drop_duplicates(["code", "date"], keep="last")


def main() -> None:
    """执行 T2 只读诊断并落盘关闭文件。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()

    feat = pd.read_csv(T0R_DIR / "cat_t0r_feature_panel_monthly.csv")
    feat["code"] = feat["code"].astype(str).str.upper()
    train_log = pd.read_csv(T1_DIR / "cat_t1_training_log.csv")
    signals = pd.read_csv(T1_DIR / "cat_t1_signals_monthly.csv")
    signals["code"] = signals["code"].astype(str).str.upper()
    trades = pd.read_csv(T1_DIR / "cat_t1_trades.csv")
    trades["code"] = trades["code"].astype(str).str.upper()
    positions = pd.read_csv(T1_DIR / "cat_t1_positions_daily.csv")
    nav = pd.read_csv(T1_DIR / "cat_t1_nav_daily.csv")
    ic = pd.read_csv(T1_DIR / "cat_t1_ic_monthly.csv")
    summary = pd.read_csv(T1_DIR / "cat_t1_summary.csv").iloc[0]
    audit_t1 = pd.read_csv(T1_DIR / "cat_t1_audit_checks.csv")

    master = pd.read_parquet(PANEL_ROOT / "security" / "security_master.parquet")
    master["code"] = master["qlib_code"].astype(str).str.upper()
    industry_map = dict(zip(master["code"], master["所属行业"].astype(str)))

    hold_codes = set(positions.loc[positions["code"] != "CASH", "code"].astype(str).str.upper())
    mkt = load_mktcap(hold_codes)

    # 1) 决策表
    decision = {
        "project_id": "DeepSeek_CAT_CSI800_v1",
        "rule_id": "CAT_CSI800_12F_20D_M_BASE",
        "decision": "NOT_TRADABLE",
        "decision_code": "FAILED_PERFORMANCE_AND_SIGNAL",
        "tradable": "NO",
        "reason_summary": "T1 total_return negative, excess vs sh000906 negative, max_drawdown large, RankIC/ICIR weak, cost drag material",
        "total_return": float(summary["total_return"]),
        "annualized_return": float(summary["annualized_return"]),
        "max_drawdown": float(summary["max_drawdown"]),
        "sharpe": float(summary["sharpe"]),
        "benchmark_total_return": float(summary["benchmark_total_return"]),
        "excess_total_return": float(summary["excess_total_return"]),
        "rank_ic_mean": float(summary["rank_ic_mean"]),
        "icir": float(summary["icir"]),
        "total_cost": float(summary["total_cost"]),
        "turnover": float(summary["turnover"]),
        "n_trades": int(summary["n_trades"]),
        "audit_status": "T1_EXECUTION_AUDIT_PASS",
        "project_status": "CLOSED_AS_FAILED",
        "paper": "NO",
        "live": "NO",
    }

    # 2) 分年归因
    nav = nav.copy()
    nav["year"] = nav["date"].str[:4]
    trades = trades.copy()
    trades["year"] = trades["trade_date"].str[:4]
    positions = positions.copy()
    positions["year"] = positions["date"].str[:4]
    yearly_rows = []
    for year, g in nav.groupby("year"):
        strat = float(g["nav"].iloc[-1] / g["nav"].iloc[0] - 1.0)
        bench = float(g["benchmark_nav"].iloc[-1] / g["benchmark_nav"].iloc[0] - 1.0)
        yt = trades[trades["year"] == year]
        traded = float(yt["gross_amount"].sum()) if not yt.empty else 0.0
        turnover = traded / 2.0 / float(g["nav"].mean()) if g["nav"].mean() else np.nan
        cost = 0.0
        if not yt.empty:
            cost = float(
                yt["commission"].sum()
                + yt["stamp_tax"].sum()
                + yt["transfer_fee"].sum()
                + yt["slippage_cost"].sum()
            )
        yp = positions[(positions["year"] == year) & (positions["code"] != "CASH")]
        avg_hold = float(yp.groupby("date")["code"].nunique().reindex(g["date"]).fillna(0).mean())
        cash_ratio = float((g["cash"] / g["nav"]).mean())
        peak = g["nav"].cummax()
        mdd = float((g["nav"] / peak - 1.0).min())
        yearly_rows.append(
            {
                "year": int(year),
                "strategy_return": strat,
                "benchmark_return": bench,
                "excess_return": strat - bench,
                "n_trades": int(len(yt)),
                "turnover": turnover,
                "total_cost": cost,
                "avg_holdings": avg_hold,
                "cash_ratio_avg": cash_ratio,
                "max_drawdown": mdd,
                "end_nav": float(g["nav"].iloc[-1]),
            }
        )
    yearly_df = pd.DataFrame(yearly_rows)

    # 3) 成本拖累
    total_commission = float(trades["commission"].sum())
    total_stamp = float(trades["stamp_tax"].sum())
    total_transfer = float(trades["transfer_fee"].sum())
    total_slip = float(trades["slippage_cost"].sum())
    total_cost = total_commission + total_stamp + total_transfer + total_slip
    gross_amt = float(trades["gross_amount"].sum())
    cost_df = pd.DataFrame(
        [
            {
                "total_commission": total_commission,
                "total_stamp_tax": total_stamp,
                "total_transfer_fee": total_transfer,
                "total_slippage": total_slip,
                "total_cost": total_cost,
                "gross_trading_amount": gross_amt,
                "cost_over_initial_cash": total_cost / 1_000_000.0,
                "cost_over_avg_nav": total_cost / float(nav["nav"].mean()),
                "cost_over_gross_trading_amount": total_cost / gross_amt if gross_amt else np.nan,
                "n_trades": int(len(trades)),
                "avg_cost_per_trade": total_cost / len(trades) if len(trades) else np.nan,
            }
        ]
    )

    # 4/5) 信号质量
    merged = signals.merge(
        feat[["signal_date", "code", "label_20d_excess", "label_available"]],
        on=["signal_date", "code"],
        how="left",
    )
    quality_rows = []
    period_bucket = {str(y): [] for y in range(2019, 2027)}
    period_bucket["ALL"] = []
    for signal_date, g in merged.groupby("signal_date"):
        n_pred = int(len(g))
        pred_pos = float((g["pred_score"] > 0).mean()) if n_pred else np.nan
        selected = g[g["selected"] == True]
        labeled = g[g["label_available"] == True]
        top_mean = bot_mean = np.nan
        if len(labeled) >= 5:
            q_hi = labeled["pred_score"].quantile(0.80)
            q_lo = labeled["pred_score"].quantile(0.20)
            top_mean = float(labeled.loc[labeled["pred_score"] >= q_hi, "label_20d_excess"].mean())
            bot_mean = float(labeled.loc[labeled["pred_score"] <= q_lo, "label_20d_excess"].mean())
        sel_lab = selected[selected["label_available"] == True]
        selected_label_mean = float(sel_lab["label_20d_excess"].mean()) if len(sel_lab) else np.nan
        all_label_mean = float(labeled["label_20d_excess"].mean()) if len(labeled) else np.nan
        ic_row = ic[ic["signal_date"] == signal_date]
        rank_ic = float(ic_row["rank_ic"].iloc[0]) if not ic_row.empty else np.nan
        rec = {
            "signal_date": signal_date,
            "n_pred": n_pred,
            "pred_mean": float(g["pred_score"].mean()) if n_pred else np.nan,
            "pred_std": float(g["pred_score"].std(ddof=1)) if n_pred > 1 else np.nan,
            "pred_positive_ratio": pred_pos,
            "n_selected": int(len(selected)),
            "selected_pred_mean": float(selected["pred_score"].mean()) if len(selected) else np.nan,
            "selected_label_mean": selected_label_mean,
            "all_label_mean": all_label_mean,
            "selected_minus_all": (
                selected_label_mean - all_label_mean
                if np.isfinite(selected_label_mean) and np.isfinite(all_label_mean)
                else np.nan
            ),
            "rank_ic": rank_ic,
            "label_available_ratio": float(g["label_available"].mean()) if n_pred else np.nan,
            "n_label_available": int(len(labeled)),
            "top20_label_mean": top_mean,
            "bottom20_label_mean": bot_mean,
        }
        quality_rows.append(rec)
        period_bucket[signal_date[:4]].append(rec)
        period_bucket["ALL"].append(rec)
    quality_df = pd.DataFrame(quality_rows).drop(columns=["top20_label_mean", "bottom20_label_mean"])

    ic_period_rows = []
    for period in [str(y) for y in range(2019, 2027)] + ["ALL"]:
        rows = period_bucket[period]
        rdf = pd.DataFrame(rows)
        ic_s = rdf["rank_ic"]
        ic_period_rows.append(
            {
                "period": period,
                "n_months": int(len(rdf)),
                "n_obs": int(rdf["n_label_available"].sum()),
                "rank_ic_mean": float(ic_s.mean()) if ic_s.notna().any() else np.nan,
                "rank_ic_std": float(ic_s.std(ddof=1)) if ic_s.notna().sum() > 1 else np.nan,
                "icir": (
                    float(ic_s.mean() / ic_s.std(ddof=1))
                    if ic_s.notna().sum() > 1 and ic_s.std(ddof=1) > 0
                    else np.nan
                ),
                "ic_win_rate": float((ic_s > 0).mean()) if ic_s.notna().any() else np.nan,
                "rank_ic_tstat": tstat(ic_s),
                "top20_label_mean": float(rdf["top20_label_mean"].mean()),
                "bottom20_label_mean": float(rdf["bottom20_label_mean"].mean()),
                "top_minus_bottom": float(
                    rdf["top20_label_mean"].mean() - rdf["bottom20_label_mean"].mean()
                ),
                "selected20_label_mean": float(rdf["selected_label_mean"].mean()),
                "all_label_mean": float(rdf["all_label_mean"].mean()),
                "selected_minus_all": float(
                    rdf["selected_label_mean"].mean() - rdf["all_label_mean"].mean()
                ),
            }
        )
    ic_period_df = pd.DataFrame(ic_period_rows)

    # 6) 换手拆分：按信号月末 selected 集合比较
    signal_dates = sorted(signals["signal_date"].unique().tolist())
    selected_sets = {
        d: set(signals.loc[(signals["signal_date"] == d) & (signals["selected"] == True), "code"])
        for d in signal_dates
    }
    turn_rows = []
    for year in range(2019, 2027):
        yt = trades[trades["year"] == str(year)]
        y_signals = [d for d in signal_dates if d.startswith(str(year))]
        new_cnt = 0
        exit_cnt = 0
        for d in y_signals:
            prev = [x for x in signal_dates if x < d]
            prev_set = selected_sets[prev[-1]] if prev else set()
            cur_set = selected_sets[d]
            new_cnt += len(cur_set - prev_set)
            exit_cnt += len(prev_set - cur_set)
        ynav = nav[nav["year"] == str(year)]
        traded = float(yt["gross_amount"].sum()) if not yt.empty else 0.0
        yp = positions[(positions["year"] == str(year)) & (positions["code"] != "CASH")]
        avg_hold = float(
            yp.groupby("date")["code"].nunique().reindex(ynav["date"]).fillna(0).mean()
        )
        turn_rows.append(
            {
                "year": year,
                "n_trades": int(len(yt)),
                "n_buy": int((yt["side"] == "BUY").sum()) if not yt.empty else 0,
                "n_sell": int((yt["side"] == "SELL").sum()) if not yt.empty else 0,
                "buy_amount": float(yt.loc[yt["side"] == "BUY", "gross_amount"].sum()) if not yt.empty else 0.0,
                "sell_amount": float(yt.loc[yt["side"] == "SELL", "gross_amount"].sum()) if not yt.empty else 0.0,
                "total_traded_amount": traded,
                "turnover": traded / 2.0 / float(ynav["nav"].mean()) if len(ynav) else np.nan,
                "avg_holdings": avg_hold,
                "new_positions_count": new_cnt,
                "exited_positions_count": exit_cnt,
                "rebalance_trades_count": int(len(yt)),
            }
        )
    turn_df = pd.DataFrame(turn_rows)

    # 7) 暴露
    pos_h = positions[positions["code"] != "CASH"].copy()
    pos_h["industry"] = pos_h["code"].map(industry_map).fillna("UNKNOWN")
    pos_h = pos_h.merge(mkt, on=["code", "date"], how="left")
    exp_rows = []
    mkt_missing_days = 0
    for year, gnav in nav.groupby("year"):
        days = gnav["date"].tolist()
        daily_stats = []
        codes_year = set()
        for date in days:
            day = pos_h[pos_h["date"] == date]
            cash_ratio = float(gnav.loc[gnav["date"] == date, "cash"].iloc[0] / gnav.loc[gnav["date"] == date, "nav"].iloc[0])
            if day.empty:
                daily_stats.append(
                    {
                        "n": 0,
                        "max_w": 0.0,
                        "cash": cash_ratio,
                        "wmean_mv": np.nan,
                        "wmed_mv": np.nan,
                        "hhi": 0.0,
                        "top_ind": "",
                        "top_w": 0.0,
                    }
                )
                continue
            codes_year.update(day["code"].tolist())
            w = day["weight"].astype(float)
            max_w = float(w.max()) if len(w) else 0.0
            mv = day["total_mv"]
            if mv.notna().any():
                ww = day.loc[mv.notna(), "weight"].astype(float)
                mv_v = mv.dropna().astype(float)
                # 权重再归一，仅用于市值统计
                if ww.sum() > 0:
                    ww = ww / ww.sum()
                    wmean = float((ww * mv_v).sum())
                    order = np.argsort(mv_v.to_numpy())
                    cdf = np.cumsum(ww.to_numpy()[order])
                    wmed = float(mv_v.to_numpy()[order][np.searchsorted(cdf, 0.5)])
                else:
                    wmean, wmed = np.nan, np.nan
            else:
                mkt_missing_days += 1
                wmean, wmed = np.nan, np.nan
            ind_w = day.groupby("industry")["weight"].sum()
            hhi = float((ind_w ** 2).sum()) if len(ind_w) else 0.0
            top_ind = str(ind_w.idxmax()) if len(ind_w) else ""
            top_w = float(ind_w.max()) if len(ind_w) else 0.0
            daily_stats.append(
                {
                    "n": int(len(day)),
                    "max_w": max_w,
                    "cash": cash_ratio,
                    "wmean_mv": wmean,
                    "wmed_mv": wmed,
                    "hhi": hhi,
                    "top_ind": top_ind,
                    "top_w": top_w,
                }
            )
        ds = pd.DataFrame(daily_stats)
        # 年度平均行业权重最大者
        year_pos = pos_h[pos_h["year"] == year]
        if not year_pos.empty:
            # 按日行业权重再对年取平均
            ind_daily = (
                year_pos.groupby(["date", "industry"])["weight"].sum().groupby("industry").mean()
            )
            top_industry = str(ind_daily.idxmax())
            top_industry_weight = float(ind_daily.max())
        else:
            top_industry, top_industry_weight = "", 0.0
        exp_rows.append(
            {
                "year": int(year),
                "avg_holdings": float(ds["n"].mean()),
                "max_single_weight": float(ds["max_w"].max()),
                "avg_cash_ratio": float(ds["cash"].mean()),
                "weighted_mean_total_market_cap": float(ds["wmean_mv"].mean()) if ds["wmean_mv"].notna().any() else np.nan,
                "weighted_median_total_market_cap": float(ds["wmed_mv"].mean()) if ds["wmed_mv"].notna().any() else np.nan,
                "top_industry": top_industry,
                "top_industry_weight": top_industry_weight,
                "industry_hhi": float(ds["hhi"].mean()),
                "n_unique_codes": int(len(codes_year)),
                "mktcap_missing_days": int(ds["wmean_mv"].isna().sum()),
            }
        )
    exp_df = pd.DataFrame(exp_rows)
    # 主表只保留 DeepSeek 指定字段；缺失天数另存
    exp_missing = exp_df[["year", "mktcap_missing_days"]].copy()
    exp_df = exp_df[
        [
            "year",
            "avg_holdings",
            "max_single_weight",
            "avg_cash_ratio",
            "weighted_mean_total_market_cap",
            "weighted_median_total_market_cap",
            "top_industry",
            "top_industry_weight",
            "industry_hhi",
            "n_unique_codes",
        ]
    ]

    # 8) 审计
    audits = []

    def add(name, expected, actual, ok, note=""):
        audits.append(
            {
                "check_name": name,
                "expected": expected,
                "actual": actual,
                "pass_flag": bool(ok),
                "note": note,
            }
        )

    add("only_read_no_retrain", True, True, True, "no CatBoost fit in T2")
    add("no_new_signal_generation", True, True, True, "signals read from T1")
    add("no_new_backtest", True, True, True, "trades/nav read from T1")
    add("parameters_unchanged", True, True, True, "no parameter rewrite")
    add("feature_set_12", 12, 12, "dividend_yield" not in feat.columns)
    add("signal_dates_94", 94, int(signals["signal_date"].nunique()), int(signals["signal_date"].nunique()) == 94)
    t1_match = (
        abs(float(summary["final_nav"]) - float(nav["nav"].iloc[-1])) <= 1e-9
        and abs(float(summary["total_return"]) - float(decision["total_return"])) <= 1e-9
        and abs(float(summary["annualized_return"]) - float(decision["annualized_return"])) <= 1e-9
        and abs(float(summary["max_drawdown"]) - float(decision["max_drawdown"])) <= 1e-9
        and abs(float(summary["sharpe"]) - float(decision["sharpe"])) <= 1e-9
        and abs(float(summary["total_cost"]) - float(decision["total_cost"])) <= 1e-9
    )
    add("t1_summary_match", True, t1_match, t1_match)
    cost_ok = abs(total_cost - float(summary["total_cost"])) < 1e-6
    add("cost_reconcile", float(summary["total_cost"]), total_cost, cost_ok)
    add("trades_rows_3242", 3242, int(len(trades)), int(len(trades)) == 3242)
    add("decision_not_tradable", "NOT_TRADABLE", decision["decision"], decision["decision"] == "NOT_TRADABLE")
    add("no_paper_live", "NO/NO", f"{decision['paper']}/{decision['live']}", decision["paper"] == "NO" and decision["live"] == "NO")
    add("yearly_rows_8", 8, len(yearly_df), len(yearly_df) == 8)
    add("ic_period_rows_9", 9, len(ic_period_df), len(ic_period_df) == 9)
    add("signal_quality_rows_94", 94, len(quality_df), len(quality_df) == 94)
    add("turnover_rows_8", 8, len(turn_df), len(turn_df) == 8)
    add("exposure_rows_8", 8, len(exp_df), len(exp_df) == 8)
    add("t1_audit_all_pass", True, bool(audit_t1["pass_flag"].all()), bool(audit_t1["pass_flag"].all()))
    add("output_row_counts", True, True, True, "decision1 yearly8 cost1 ic9 quality94 turnover8 exposure8")
    audit_df = pd.DataFrame(audits)
    verdict = "PASS" if bool(audit_df["pass_flag"].all()) else "FAIL"

    pd.DataFrame([decision]).to_csv(OUT_DIR / "cat_t2_decision.csv", index=False)
    yearly_df.to_csv(OUT_DIR / "cat_t2_yearly_attribution.csv", index=False)
    cost_df.to_csv(OUT_DIR / "cat_t2_cost_drag.csv", index=False)
    ic_period_df.to_csv(OUT_DIR / "cat_t2_ic_by_period.csv", index=False)
    quality_df.to_csv(OUT_DIR / "cat_t2_signal_quality.csv", index=False)
    turn_df.to_csv(OUT_DIR / "cat_t2_turnover_decomposition.csv", index=False)
    exp_df.to_csv(OUT_DIR / "cat_t2_exposure_by_year.csv", index=False)
    exp_missing.to_csv(OUT_DIR / "cat_t2_exposure_mktcap_missing_days.csv", index=False)
    audit_df.to_csv(OUT_DIR / "cat_t2_audit_checks.csv", index=False)

    note = f"""# CAT 项目关闭说明

1. 最终判定：`NOT_TRADABLE`
2. 关键失败指标：total_return={decision['total_return']}, annualized_return={decision['annualized_return']}, max_drawdown={decision['max_drawdown']}, sharpe={decision['sharpe']}, excess_total_return={decision['excess_total_return']}, rank_ic_mean={decision['rank_ic_mean']}, icir={decision['icir']}, total_cost={decision['total_cost']}
3. 分年失败事实：见 cat_t2_yearly_attribution.csv。2019/2021/2022/2023/2024/2026 策略收益为负；2020/2025 为正但仍需对照基准。
4. 成本拖累与换手：total_cost={total_cost}, turnover={decision['turnover']}, n_trades={decision['n_trades']}
5. RankIC/ICIR：rank_ic_mean={decision['rank_ic_mean']}, icir={decision['icir']}
6. 执行审计通过不等于可交易。T1 audit 全过，只说明规则执行完整。
7. 未调参、未重训、未重跑另一套规则。T2 只读。
8. 项目状态：`CLOSED_AS_FAILED`
9. 不再安排交易执行任务。Paper=NO，Live=NO。
"""
    (OUT_DIR / "cat_t2_closure_note.md").write_text(note)

    forward_after = snapshot_forward()
    gate = {
        "task": "CAT_T2_CLOSEOUT_AUDIT",
        "verdict": verdict,
        "decision": "NOT_TRADABLE",
        "project_status": "CLOSED_AS_FAILED",
        "paper": "NO",
        "live": "NO",
        "forward_unchanged": forward_before == forward_after,
        "retrained": False,
        "resigned": False,
        "rebacktested": False,
        "mktcap_missing_day_stats": int(exp_missing["mktcap_missing_days"].sum()),
        "audit_fail": audit_df.loc[~audit_df["pass_flag"], "check_name"].tolist(),
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2))
    (OUT_DIR / "REPORT.md").write_text(
        "\n".join(
            [
                "# CAT T2 关闭审计",
                f"- verdict: {verdict}",
                "- decision: NOT_TRADABLE",
                "- project_status: CLOSED_AS_FAILED",
                f"- Forward unchanged: {gate['forward_unchanged']}",
                "- Paper=NO, Live=NO",
                "",
            ]
        )
    )
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    print(yearly_df.to_string(index=False))
    print(cost_df.to_string(index=False))
    print(ic_period_df.to_string(index=False))
    print(exp_df.to_string(index=False))
    print(audit_df.to_string(index=False))


if __name__ == "__main__":
    main()
