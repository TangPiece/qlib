"""
Rolling21D_VolPrice 冻结协议 —— 11 个任务全部完成后的评价（只读 recorder，不训练、不改 mlruns）。

流程（全部为冻结协议已预注册的步骤，任一断言失败即中止，不输出指标）：
1. 前置：冻结清单 sha256 校验通过；RUN_LOG.jsonl 显示 11 个任务均 QRUN_DONE。
2. 定位 recorder：实验 Rolling21D_VolPrice_v1 中状态 FINISHED 的 recorder，按保存的 config（模型类 + seed）
   映射到 11 个任务，每个任务恰好 1 个；中断遗留的 RUNNING recorder 只计数、不参与评价。
3. 运行后核验：
   - A_LightGBM：seed_audit 中实际生效的 6 个子种子 = seed；bagging_freq = 0；num_threads = 1；
   - B_LSTM：valid_eval_rows = 66,009；5 个 seed 的初始参数 sha256 两两不同；
4. R06：protocol_eval.align_and_assert（pred 280,736 行、有效标签 280,384 行、逐行对齐、逐日截面数）。
5. 指标：protocol_eval.seed_metrics（Rank IC 均值 / ICIR / NW t / 非重叠诊断 / 年度）+ full_report
   （5+5 个 seed 与 Ridge 全部列出、中位数、A/B 三条件；c2 仅为方向一致性描述）。
   同时记录 SigAnaRecord 写入 recorder 的 Qlib 原生指标（IC、ICIR、Rank IC、Rank ICIR）。
产物：FROZEN_RUN_RESULTS.json。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/evaluate_frozen_runs_v1.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))
import protocol_eval as pe  # noqa: E402

EXP_NAME = "Rolling21D_VolPrice_v1"
TASKS = ["A_Ridge"] + [f"A_LightGBM_seed{s}" for s in range(5)] + [f"B_LSTM_seed{s}" for s in range(5)]
LGB_SUB_SEEDS = ["data_random_seed", "feature_fraction_seed", "bagging_seed", "drop_seed", "extra_seed", "objective_seed"]


def _jsonable(o):
    """把 numpy 标量 / 整数键字典转换为可写 JSON 的对象。"""
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def task_name(params: dict) -> str:
    """
    由 recorder params（qrun 把 task 配置展平写入）还原任务名（模型类 + seed）。
    不反序列化 config 对象：其中含训练好的模型，macOS 上同进程加载 LightGBM 与 torch 模型会段错误。
    """
    cls = params["model.class"]
    if cls == "LinearModel":
        return "A_Ridge"
    prefix = {"LGBModelAudited": "A_LightGBM", "LSTMFullEval": "B_LSTM"}[cls]
    return f"{prefix}_seed{params['model.kwargs.seed']}"


def main() -> None:
    # 1. 前置校验：冻结清单未变；11 个任务均正常结束
    vr = subprocess.run([sys.executable, str(OUT_DIR / "freeze_protocol_v1.py"), "--verify"], capture_output=True, text=True)
    assert vr.returncode == 0, "冻结清单校验失败"
    events = [json.loads(line) for line in (OUT_DIR / "RUN_LOG.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    done = {e["task"] for e in events if e["event"] == "QRUN_DONE"}
    assert done == set(TASKS), f"未全部完成：缺 {sorted(set(TASKS) - done)}"

    import qlib
    from qlib.workflow import R

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn",
              exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                           "kwargs": {"uri": "file:" + str(OUT_DIR / "mlruns"), "default_exp_name": EXP_NAME}})

    # 2. 定位 recorder：每个任务恰好 1 个 FINISHED
    recs = R.list_recorders(experiment_name=EXP_NAME)
    by_task, unfinished = {}, []
    for rid, rec in recs.items():
        if rec.info["status"] != "FINISHED":
            unfinished.append({"recorder_id": rid, "status": rec.info["status"]})
            continue
        name = task_name(rec.list_params())
        assert name not in by_task, f"{name} 存在多个 FINISHED recorder"
        by_task[name] = rec
    assert set(by_task) == set(TASKS), f"FINISHED recorder 与任务不一致：{sorted(by_task)}"

    ref = pe.load_reference()
    results, audits, native = {}, {}, {}
    for t in TASKS:
        rec = by_task[t]
        native[t] = {k: rec.list_metrics().get(k) for k in ("IC", "ICIR", "Rank IC", "Rank ICIR")}
        # 4. R06 对齐断言（失败即抛出）
        df = pe.align_and_assert(rec.load_object("pred.pkl"), rec.load_object("label.pkl"), ref)
        results[t] = pe.seed_metrics(df)
        if t != "A_Ridge":
            audits[t] = rec.load_object("seed_audit.pkl")

    # 3. 运行后核验
    post = {}
    for s in range(5):
        eff = audits[f"A_LightGBM_seed{s}"]["effective_params"]
        post[f"A_LightGBM_seed{s}"] = {
            "sub_seeds_equal_seed": all(str(eff[k]) == str(s) for k in LGB_SUB_SEEDS),
            "bagging_freq_0": str(eff["bagging_freq"]) == "0",
            "num_threads_1": str(eff["num_threads"]) == "1",
            "best_iteration": audits[f"A_LightGBM_seed{s}"]["best_iteration"],
            "model_sha256": audits[f"A_LightGBM_seed{s}"]["model_sha256"],
        }
    lstm = [audits[f"B_LSTM_seed{s}"] for s in range(5)]
    for s, a in enumerate(lstm):
        post[f"B_LSTM_seed{s}"] = {"valid_eval_rows_66009": a["valid_eval_rows"] == 66009, "best_epoch": a["best_epoch"],
                                   "epochs_run": a["epochs_run"], "best_valid_metric": a["best_valid_metric"],
                                   "init_param_sha256": a["init_param_sha256"], "final_param_sha256": a["final_param_sha256"]}
    post["B_LSTM_init_sha_pairwise_distinct"] = len({a["init_param_sha256"] for a in lstm}) == 5
    post_ok = post["B_LSTM_init_sha_pairwise_distinct"] and all(
        all(v for k, v in d.items() if isinstance(v, bool)) for k, d in post.items() if isinstance(d, dict)
    )
    assert post_ok, f"运行后核验失败：{post}"

    # 5. 完整报告（逐 seed + Ridge + 中位数 + A/B 判定）
    a_ps = {s: results[f"A_LightGBM_seed{s}"] for s in range(5)}
    b_ps = {s: results[f"B_LSTM_seed{s}"] for s in range(5)}
    report = pe.full_report(a_ps, b_ps, results["A_Ridge"])
    out = {
        "experiment": EXP_NAME,
        "recorders": {t: by_task[t].id for t in TASKS},
        "unfinished_recorders_kept_not_evaluated": unfinished,
        "post_run_checks": post,
        "post_run_checks_pass": post_ok,
        "r06_alignment_all_pass": True,
        "qlib_native_sigana_metrics": native,
        "full_report": report,
    }
    (OUT_DIR / "FROZEN_RUN_RESULTS.json").write_text(json.dumps(_jsonable(out), ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(_jsonable({"post_run_checks_pass": post_ok, "ab_decision": report["ab_decision"]}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
