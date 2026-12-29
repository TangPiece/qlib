"""中期评价：只读已完成的 4 个 LightGBM 特征集（20 个 recorder）的 pred / label，不做回测、不写控制台。

指标与 evaluate_and_backtest_v1.py 相同（冻结包 protocol_eval：先 R06 对齐断言，再算 Rank IC / NW t / ICIR）；
5-seed 集成 = 各 seed 逐日截面百分位秩取均值。输出 INTERIM_LGB_RESULTS.json。
"""

import json
import sys
from pathlib import Path

import pandas as pd

sys.dont_write_bytecode = True  # 只读导入冻结包模块
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent / "Rolling21D_VolPrice_Spec_v1"))
sys.path.insert(0, str(OUT))
import protocol_eval as pe  # noqa: E402
from evaluate_and_backtest_v1 import EXP, frozen_baseline, jsonable  # noqa: E402

COMBOS = ["Alpha158_LGB", "Alpha360_LGB", "L2_LGB", "Alpha158_L2_LGB"]


def main():
    import qlib
    from qlib.workflow import R

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn",
              exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                           "kwargs": {"uri": "file:" + str(OUT / "mlruns"), "default_exp_name": EXP}})
    recs = {r.info["name"]: r for r in R.list_recorders(experiment_name=EXP).values() if r.info["status"] == "FINISHED"}
    ref = pe.load_reference()
    out = {"frozen_baseline": frozen_baseline(), "summary": {}}
    for combo in COMBOS:
        per_seed, ranks, label = {}, [], None
        for s in range(5):
            rec = recs[f"{combo}_seed{s}"]
            pred, label = rec.load_object("pred.pkl"), rec.load_object("label.pkl")
            per_seed[s] = pe.seed_metrics(pe.align_and_assert(pred, label, ref))
            ranks.append(pe._as_series(pred).groupby(level="datetime").rank(pct=True))
        summ = pe.model_summary(per_seed)
        ens = pd.concat(ranks, axis=1).mean(axis=1)
        em = pe.seed_metrics(pe.align_and_assert(ens, label, ref))
        summ["per_seed_rank_ic"] = {s: per_seed[s]["rank_ic_mean"] for s in per_seed}
        summ["ensemble5"] = {k: v for k, v in em.items() if k != "non_overlap"}
        out["summary"][combo] = summ
        print(combo, "medRankIC %.4f  medNWt %.2f  ensRankIC %.4f  ensNWt %.2f" % (
            summ["median_rank_ic_mean"], summ["median_nw_t"], em["rank_ic_mean"], em["nw_t"]),
            "yearly_med", {y: round(v, 4) for y, v in summ["yearly_median"].items()}, flush=True)
    (OUT / "INTERIM_LGB_RESULTS.json").write_text(json.dumps(jsonable(out), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
