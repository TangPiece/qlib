"""
Rolling5D 特征集对比（周度）：评价 + 5-seed 集成的控制台展示回测。

1. 对齐检查（周度没有冻结参照，改为包内自洽检查）：同一 (特征集, 模型) 的 5 个 seed 与所有组合之间
   pred 键集合完全相同、pred 无 NaN、label 逐行一致；评价样本 = 有效标签行。
2. 指标：日度截面 Rank IC 均值 / NW t（Bartlett，lag 5 = 标签重叠长度）/ ICIR / 5 个起点的非重叠均值 / 年度；
   复用冻结包 protocol_eval 的函数，只把 lag 与 h 改成 5。每个组合取 5 seed 中位数。
3. 集成：5 个 seed 逐日截面百分位秩取均值。
4. 展示回测：集成信号 × 10 万 / 20 万，Top10 等权、每 5 个交易日调仓、open 成交、含成本（交易设置与 21D 版相同），
   Qlib 原生 PortAnaRecord；结果写入控制台「历史训练结果」。
Paper = NO，Live = NO，不改 EP Forward。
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
CONSOLE_RUNS = EXAMPLES / "console" / "data" / "runs"
for p in (OUT.parent / "Rolling21D_VolPrice_Spec_v1", OUT.parent / "Rolling21D_VolPrice_Console_Backtest_v1",
          OUT.parent / "Rolling21D_FeatureSet_Comparison_v1", EXAMPLES / "benchmarks" / "LightGBM"):
    sys.path.insert(0, str(p))
import protocol_eval as pe  # noqa: E402
from evaluate_and_backtest_v1 import jsonable, port_config  # noqa: E402

EXP = "Rolling5D_FeatureSet_Comparison_v1"
EXP_BT = "Rolling5D_FeatureSet_Console_Backtest_v1"
COMBOS = [("Alpha158", "LGB"), ("Alpha360", "LGB"), ("L2", "LGB"), ("Alpha158_L2", "LGB"), ("Alpha360", "LSTM")]
SEEDS = [0, 1, 2, 3, 4]
H = 5  # 标签跨度 = NW lag = 非重叠步长 = 调仓间隔
CAPITALS = [(100_000, "10w"), (200_000, "20w")]
TOPK = 10


def metrics_5d(df: pd.DataFrame) -> dict:
    """单个 seed 的指标：与 21D 版同一套函数，lag / 非重叠步长改为 5。"""
    ric = pe.daily_rank_ic(df)
    nw = pe.newey_west_t(ric, lag=H)
    return {"rank_ic_mean": nw["mean"], "nw_t": nw["t"], "icir": pe.icir(ric),
            "non_overlap": pe.non_overlapping(ric, h=H), "yearly": pe.yearly(ric), "n_days": int(ric.notna().sum())}


def eval_frame(pred, label, ref_index) -> pd.DataFrame:
    """包内对齐检查后返回有效标签行的 (pred, label)；任一不满足即抛错。"""
    p, l = pe._as_series(pred), pe._as_series(label)
    assert p.index.is_unique and l.index.is_unique, "存在重复键"
    assert p.index.equals(ref_index), "pred 键集合与本包参照不一致"
    assert not p.isna().any(), "pred 含 NaN"
    assert l.index.equals(p.index), "label 与 pred 键不对齐"
    df = pd.DataFrame({"pred": p.to_numpy(), "label": l.to_numpy(dtype="float64")}, index=p.index)
    return df[df["label"].notna()]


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
    recs = {}
    for rec in R.list_recorders(experiment_name=EXP).values():
        if rec.info["status"] == "FINISHED":
            assert rec.info["name"] not in recs, f"{rec.info['name']} 存在多个 FINISHED recorder"
            recs[rec.info["name"]] = rec

    # 本包参照：第一个 recorder 的键集合与标签；其余 24 个必须与之逐行一致
    first = recs[f"{COMBOS[0][0]}_{COMBOS[0][1]}_seed0"]
    ref_label = pe._as_series(first.load_object("label.pkl"))
    ref_index = ref_label.index

    per_run, summary, ens_preds = {}, {}, {}
    for fs, model in COMBOS:
        combo = f"{fs}_{model}"
        per_seed, ranks = {}, []
        for s in SEEDS:
            rec = recs[f"{combo}_seed{s}"]
            pred, label = rec.load_object("pred.pkl"), rec.load_object("label.pkl")
            assert np.array_equal(pe._as_series(label).to_numpy(), ref_label.to_numpy(), equal_nan=True), "label 不一致"
            per_seed[s] = metrics_5d(eval_frame(pred, label, ref_index))
            per_run[f"{combo}_seed{s}"] = {"recorder_id": rec.id, **per_seed[s]}
            ranks.append(pe._as_series(pred).groupby(level="datetime").rank(pct=True))
        med = lambda f: float(np.median([f(per_seed[k]) for k in SEEDS]))  # noqa: E731
        years = sorted({y for k in SEEDS for y in per_seed[k]["yearly"]})
        ens = pd.concat(ranks, axis=1).mean(axis=1)
        em = metrics_5d(eval_frame(ens, ref_label, ref_index))
        summary[combo] = {
            "median_rank_ic_mean": med(lambda m: m["rank_ic_mean"]), "median_nw_t": med(lambda m: m["nw_t"]),
            "median_icir": med(lambda m: m["icir"]),
            "median_non_overlap_mean": med(lambda m: m["non_overlap"]["mean_over_offsets"]),
            "yearly_median": {y: float(np.median([per_seed[k]["yearly"][y] for k in SEEDS])) for y in years},
            "per_seed_rank_ic": {s: per_seed[s]["rank_ic_mean"] for s in SEEDS},
            "ensemble5": {k: v for k, v in em.items() if k != "non_overlap"},
        }
        ens_preds[combo] = ens.to_frame("score")
        print(combo, "median RankIC %.4f NW t %.2f ens RankIC %.4f" % (
            summary[combo]["median_rank_ic_mean"], summary[combo]["median_nw_t"], em["rank_ic_mean"]), flush=True)

    # 集成信号展示回测 → 控制台
    name_map = epv.load_or_build_name_map(epv.NAME_MAP_PATH)
    intervals = epv.load_industry_intervals(epv.DEFAULT_INDUSTRY_MAP)
    label_df = ref_label.to_frame("LABEL0")
    bt_rows = []
    for combo, pred in ens_preds.items():
        keep = sorted(pred.index.get_level_values("datetime").unique())[::H]  # 固定起点 0，每第 5 个交易日一个信号
        sub = pred[pred.index.get_level_values("datetime").isin(keep)]
        ic, ric = calc_ic(pred["score"], ref_label.reindex(pred.index))
        for account, tag in CAPITALS:
            exp_name = f"Rolling5D_{combo}_ens5_{tag}_top{TOPK}_5d"
            with R.start(experiment_name=EXP_BT, recorder_name=exp_name):
                rec = R.get_recorder()
                rec.log_params(combo=combo, seeds="0-4", ensemble="mean_of_daily_pct_rank", account=account,
                               topk=TOPK, rebalance_step=H, n_rebalance_signals=len(keep))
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
                "note": "Rolling5D 周度特征集对比（探索性，用户授权）：5-seed 集成信号的展示用回测；非研究结论",
                "source": {"train_experiment": EXP, "combo": combo, "seeds": SEEDS, "ensemble": "mean_of_daily_pct_rank",
                           "rebalance_every_trading_days": H, "topk": TOPK, "weighting": "equal",
                           "deal_price": "open", "backtest_mlruns_experiment": EXP_BT},
            }
            CONSOLE_RUNS.mkdir(parents=True, exist_ok=True)
            (CONSOLE_RUNS / f"{exp_name}_positions.json").write_text(
                json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            (CONSOLE_RUNS / f"{exp_name}_train_profile.json").write_text(json.dumps({
                "exp_name": exp_name, "default_exp_name": exp_name, "model": combo, "yaml": None,
                "account": account, "account_tag": tag, "topk": TOPK, "n_drop": None, "position_tag": None,
                "horizon": H, "handler": combo.rsplit("_", 1)[0], "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            ewc = metrics["port"]["excess_with_cost"]
            row = {"exp_name": exp_name, "combo": combo, "account": account,
                   "last_value": payload["last_account_value"],
                   "excess_ann_with_cost": ewc.get("annualized_return"),
                   "excess_ir_with_cost": ewc.get("information_ratio"),
                   "excess_mdd_with_cost": ewc.get("max_drawdown")}
            bt_rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)

    out = {"experiment": EXP, "horizon": H, "summary": summary, "per_run": per_run,
           "console_backtest": {"experiment": EXP_BT, "step": H, "topk": TOPK, "rows": bt_rows},
           "runtime_sec": round(time.time() - t0, 1)}
    (OUT / "FEATURESET_5D_RESULTS.json").write_text(json.dumps(jsonable(out), ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
    print("done", round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
