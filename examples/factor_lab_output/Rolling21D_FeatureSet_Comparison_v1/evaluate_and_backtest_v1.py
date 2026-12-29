"""
特征集对比：评价 + 5-seed 集成的控制台展示回测。

1. 评价：每个 recorder 的 pred / label 先过冻结包 protocol_eval.align_and_assert（样本键、标签数值、逐日截面数
   与冻结 OOS 参照完全一致 → 与冻结结果可直接对比），再算同一套指标（Rank IC 均值 / NW t(lag20) / ICIR /
   非重叠均值 / 年度）；每个 (特征集, 模型) 取 5 seed 中位数，并列出冻结基线。
2. 集成：同一 (特征集, 模型) 的 5 个 seed 预测各自做逐日截面百分位秩后取均值（不挑 seed）。
3. 展示回测：集成信号 × 10 万 / 20 万，Top10 等权、每 21 个交易日调仓（与 Rolling21D_VolPrice_Console_Backtest_v1
   完全相同的策略与交易所设置），Qlib 原生 PortAnaRecord；结果写入控制台「历史训练结果」。
Paper = NO，Live = NO，不改 EP Forward，不写冻结包。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True  # 只读导入冻结包模块，不在冻结目录生成 pyc
OUT = Path(__file__).resolve().parent
EXAMPLES = OUT.parents[1]
FROZEN = OUT.parent / "Rolling21D_VolPrice_Spec_v1"
CONSOLE_BT = OUT.parent / "Rolling21D_VolPrice_Console_Backtest_v1"
CONSOLE_RUNS = EXAMPLES / "console" / "data" / "runs"
for p in (FROZEN, CONSOLE_BT, EXAMPLES / "benchmarks" / "LightGBM"):
    sys.path.insert(0, str(p))
import protocol_eval as pe  # noqa: E402

EXP = "Rolling21D_FeatureSet_Comparison_v1"
EXP_BT = "Rolling21D_FeatureSet_Console_Backtest_v1"
COMBOS = [("Alpha158", "LGB"), ("Alpha360", "LGB"), ("L2", "LGB"), ("Alpha158_L2", "LGB"), ("Alpha360", "LSTM")]
SEEDS = [0, 1, 2, 3, 4]
CAPITALS = [(100_000, "10w"), (200_000, "20w")]
STEP, TOPK = 21, 10
BT_START, BT_END = "2023-01-03", "2026-11-19"


def port_config(account: int) -> dict:
    """与 Rolling21D_VolPrice_Console_Backtest_v1 相同：Top10 等权调仓 + open 成交 + 涨跌停 9.5% + 双边成本。"""
    return {
        "strategy": {"class": "TopkEqualWeightRebalanceStrategy", "module_path": "topk_equal_weight_strategy",
                     "kwargs": {"signal": "<PRED>", "topk": TOPK}},
        "backtest": {"start_time": BT_START, "end_time": BT_END, "account": account, "benchmark": "SH000300",
                     "exchange_kwargs": {"codes": "csi300", "limit_threshold": 0.095, "deal_price": "open",
                                         "open_cost": 0.0005, "close_cost": 0.0015, "min_cost": 5}},
    }


def frozen_baseline() -> dict:
    """冻结 Rolling21D_VolPrice_v1 的 5-seed 中位数（只读 FROZEN_RUN_RESULTS.json）。"""
    fr = json.loads((FROZEN / "FROZEN_RUN_RESULTS.json").read_text())["full_report"]
    keys = ["median_rank_ic_mean", "median_nw_t", "median_icir", "median_non_overlap_mean", "yearly_median"]
    return {"Custom11_LGB(冻结 A_LightGBM)": {k: fr["A_LightGBM"]["median"][k] for k in keys},
            "Custom126seq_LSTM(冻结 B_LSTM)": {k: fr["B_LSTM"]["median"][k] for k in keys},
            "Custom11_Ridge(冻结 A_Ridge)": {"rank_ic_mean": fr["A_Ridge_reference"]["rank_ic_mean"],
                                           "nw_t": fr["A_Ridge_reference"]["nw_t"]}}


def jsonable(o):
    """numpy 标量 / 整数键 → 可写 JSON。"""
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def main() -> None:
    t0 = time.time()
    import qlib
    from qlib.contrib.eva.alpha import calc_ic
    from qlib.workflow import R
    from qlib.workflow.record_temp import PortAnaRecord

    import export_positions_view as epv

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn",
              exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                           "kwargs": {"uri": "file:" + str(OUT / "mlruns"), "default_exp_name": EXP}})

    # 1. 定位 recorder：每个 (特征集, 模型, seed) 恰好一个 FINISHED
    recs = {}
    for rid, rec in R.list_recorders(experiment_name=EXP).items():
        if rec.info["status"] != "FINISHED":
            continue
        name = rec.info["name"]
        assert name not in recs, f"{name} 存在多个 FINISHED recorder"
        recs[name] = rec
    ref = pe.load_reference()

    per_run, summary, ens_preds, label_any = {}, {}, {}, None
    for fs, model in COMBOS:
        combo = f"{fs}_{model}"
        per_seed, ranks = {}, []
        for s in SEEDS:
            rec = recs[f"{combo}_seed{s}"]
            pred, label = rec.load_object("pred.pkl"), rec.load_object("label.pkl")
            df = pe.align_and_assert(pred, label, ref)  # R06：与冻结样本 / 标签逐行一致，否则抛错
            per_seed[s] = pe.seed_metrics(df)
            per_run[f"{combo}_seed{s}"] = {"recorder_id": rec.id, **per_seed[s]}
            p = pe._as_series(pred)
            ranks.append(p.groupby(level="datetime").rank(pct=True))  # 逐日截面百分位秩，消除各 seed 尺度差
            label_any = label
        summary[combo] = pe.model_summary(per_seed)
        ens = pd.concat(ranks, axis=1).mean(axis=1).rename("score")
        ens_df = pe.align_and_assert(ens, label_any, ref)
        summary[combo]["ensemble5"] = {k: v for k, v in pe.seed_metrics(ens_df).items() if k != "non_overlap"}
        ens_preds[combo] = ens.to_frame("score")
        print(combo, "median RankIC", round(summary[combo]["median_rank_ic_mean"], 4),
              "NW t", round(summary[combo]["median_nw_t"], 2),
              "ens RankIC", round(summary[combo]["ensemble5"]["rank_ic_mean"], 4), flush=True)

    # 2. 集成信号展示回测 → 控制台
    name_map = epv.load_or_build_name_map(epv.NAME_MAP_PATH)
    intervals = epv.load_industry_intervals(epv.DEFAULT_INDUSTRY_MAP)
    label_df = label_any if isinstance(label_any, pd.DataFrame) else label_any.to_frame("LABEL0")
    bt_rows = []
    for combo, pred in ens_preds.items():
        days_all = sorted(pred.index.get_level_values("datetime").unique())
        keep = days_all[::STEP]  # 固定起点 0，每第 21 个交易日一个信号截面
        sub = pred[pred.index.get_level_values("datetime").isin(keep)]
        ic, ric = calc_ic(pred["score"], label_df.iloc[:, 0].reindex(pred.index))
        for account, tag in CAPITALS:
            exp_name = f"Rolling21D_{combo}_ens5_{tag}_top{TOPK}_21d"
            with R.start(experiment_name=EXP_BT, recorder_name=exp_name):
                rec = R.get_recorder()
                rec.log_params(combo=combo, seeds="0-4", ensemble="mean_of_daily_pct_rank", account=account,
                               topk=TOPK, rebalance_step=STEP, n_rebalance_signals=len(keep))
                rec.save_objects(**{"pred.pkl": sub, "label.pkl": label_df})
                rec.save_objects(artifact_path="sig_analysis", **{"ic.pkl": ic, "ric.pkl": ric})
                PortAnaRecord(rec, port_config(account), risk_analysis_freq="day").generate()
                rec_id = rec.id
            positions = rec.load_object(epv.POSITIONS_ARTIFACT)
            _, days = epv.build_day_frames(positions, name_map=name_map, industry_intervals=intervals)
            metrics = epv.collect_metrics(rec)
            payload = {
                "exp_name": exp_name, "recorder_id": str(rec_id),
                "start": days[0]["date"] if days else "", "end": days[-1]["date"] if days else "",
                "first_account_value": days[0]["account_value"] if days else None,
                "last_account_value": days[-1]["account_value"] if days else None,
                "metrics": metrics, "yearly_excess": epv.collect_yearly_excess(rec), "days": days,
                "paper": False, "live": False,
                "note": "Rolling21D 特征集对比（探索性，用户授权）：5-seed 集成信号的展示用回测；非研究结论",
                "source": {"train_experiment": EXP, "combo": combo, "seeds": SEEDS, "ensemble": "mean_of_daily_pct_rank",
                           "rebalance_every_trading_days": STEP, "topk": TOPK, "weighting": "equal",
                           "deal_price": "open", "backtest_mlruns_experiment": EXP_BT},
            }
            CONSOLE_RUNS.mkdir(parents=True, exist_ok=True)
            (CONSOLE_RUNS / f"{exp_name}_positions.json").write_text(
                json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            (CONSOLE_RUNS / f"{exp_name}_train_profile.json").write_text(json.dumps({
                "exp_name": exp_name, "default_exp_name": exp_name, "model": combo, "yaml": None,
                "account": account, "account_tag": tag, "topk": TOPK, "n_drop": None, "position_tag": None,
                "horizon": STEP, "handler": combo.rsplit("_", 1)[0], "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            ewc = metrics["port"]["excess_with_cost"]
            row = {"exp_name": exp_name, "combo": combo, "account": account,
                   "last_value": payload["last_account_value"],
                   "excess_ann_with_cost": ewc.get("annualized_return"),
                   "excess_ir_with_cost": ewc.get("information_ratio"),
                   "excess_mdd_with_cost": ewc.get("max_drawdown")}
            bt_rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)

    out = {"experiment": EXP, "frozen_baseline": frozen_baseline(), "summary": summary, "per_run": per_run,
           "console_backtest": {"experiment": EXP_BT, "start": BT_START, "end": BT_END, "step": STEP, "topk": TOPK,
                                "rows": bt_rows},
           "runtime_sec": round(time.time() - t0, 1)}
    (OUT / "FEATURESET_RESULTS.json").write_text(json.dumps(jsonable(out), ensure_ascii=False, indent=2), encoding="utf-8")
    print("done", round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
