"""
Rolling21D 特征集对比（探索性，用户授权）：Alpha158 / Alpha360 / L2 日频 / Alpha158+L2 在同一 21 日框架下训练。

与冻结的 Rolling21D_VolPrice_v1 只换特征集，其余全部沿用（保证可与冻结结果直接对比）：
- Universe：csi300 PIT + 同一 ExpressionDFilter（21 日 7 字段全有数）
- 标签：Ref($close, -21) / Ref($open, -1) - 1；learn：DropnaLabel + CSRankNorm(label)
- 特征处理：RobustZScoreNorm(clip, fit 2017-01-03 ~ 2021-12-02)；LSTM 额外 Fillna（Qlib 官方 Alpha360 配置同样如此）
- 切分：train 2017-01-03 ~ 2021-12-02 / valid 2022-01-04 ~ 2022-12-01 / test 2023-01-03 ~ 2026-11-19
- 模型：LightGBM 超参数逐字沿用冻结配置（来自 Qlib Alpha158 基准），seed 0–4；
        LSTM 超参数逐字沿用 Qlib Alpha360 基准（d_feat=6），seed 0–4
- 特征：Alpha158 / Alpha360 取 Qlib 原生 Alpha158 handler / Alpha360DL 的特征表达式；L2 取仓库 get_l2_feature_config（100 列）
训练与记录全部走 Qlib 原生：DatasetH + 模型 fit + SignalRecord + SigAnaRecord，写入本包独立 mlruns。
不触碰冻结包 recorder；Paper = NO，Live = NO，不改 EP Forward。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_FeatureSet_Comparison_v1/run_featureset_train_v1.py --job lgb
    .venv/bin/python examples/factor_lab_output/Rolling21D_FeatureSet_Comparison_v1/run_featureset_train_v1.py --job lstm
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent
EXP = "Rolling21D_FeatureSet_Comparison_v1"
SEEDS = [0, 1, 2, 3, 4]
FIT_START, FIT_END = "2017-01-03", "2021-12-02"
SEGMENTS = {"train": ["2017-01-03", "2021-12-02"], "valid": ["2022-01-04", "2022-12-01"],
            "test": ["2023-01-03", "2026-11-19"]}
LABEL = (["Ref($close, -21) / Ref($open, -1) - 1"], ["LABEL0"])
# 与冻结配置相同的样本过滤：21 日窗口内 7 个行情字段全部有数（7 × 21 = 147）
FILTER = {"filter_type": "ExpressionDFilter", "filter_start_time": None, "filter_end_time": None, "keep": False,
          "rule_expression": "(Count($open, 21) + Count($high, 21) + Count($low, 21) + Count($close, 21)"
                             " + Count($volume, 21) + Count($amount, 21) + Count($vwap, 21)) >= 147"}
# LightGBM：冻结配置逐字（Qlib Alpha158 基准超参数）；num_threads 由 1 改 4 只为提速，deterministic 保证可复现
LGB_KWARGS = {"loss": "mse", "colsample_bytree": 0.8879, "learning_rate": 0.2, "subsample": 0.8789,
              "lambda_l1": 205.6999, "lambda_l2": 580.9768, "max_depth": 8, "num_leaves": 210, "num_threads": 4,
              "deterministic": True, "force_row_wise": True, "early_stopping_rounds": 50, "num_boost_round": 1000}
LGB_SUB_SEEDS = ["seed", "data_random_seed", "feature_fraction_seed", "bagging_seed", "drop_seed", "extra_seed",
                 "objective_seed"]
# LSTM：Qlib Alpha360 基准超参数逐字（与冻结 B_LSTM 相同）
LSTM_KWARGS = {"d_feat": 6, "hidden_size": 64, "num_layers": 2, "dropout": 0.0, "n_epochs": 200, "lr": 0.001,
               "early_stop": 20, "batch_size": 800, "metric": "loss", "loss": "mse", "optimizer": "adam", "GPU": 0,
               "torch_num_threads": 4}


def feature_config(name: str) -> tuple[list, list]:
    """按特征集名返回 (表达式列表, 列名列表)；拼接时加前缀防止列名冲突。"""
    from qlib.contrib.data.handler import Alpha158
    from qlib.contrib.data.l2_daily import get_l2_feature_config
    from qlib.contrib.data.loader import Alpha360DL

    if name == "Alpha158":
        return Alpha158.get_feature_config(None)  # 原生 Alpha158 handler 的 158 列（实例方法不依赖 self）
    if name == "Alpha360":
        return Alpha360DL.get_feature_config()
    if name == "L2":
        return get_l2_feature_config()
    if name == "Alpha158_L2":
        f1, n1 = Alpha158.get_feature_config(None)
        f2, n2 = get_l2_feature_config()
        return list(f1) + list(f2), [f"a158_{n}" for n in n1] + [f"l2_{n}" for n in n2]
    raise ValueError(name)


def dataset_config(fs: str, fillna: bool) -> dict:
    """DatasetH 配置：只有特征表达式随特征集变化；fillna=True 时在 RobustZScoreNorm 后补 0（LSTM 不接受 NaN）。"""
    fields, names = feature_config(fs)
    infer = [{"class": "RobustZScoreNorm", "kwargs": {"fields_group": "feature", "clip_outlier": True,
                                                      "fit_start_time": FIT_START, "fit_end_time": FIT_END}}]
    if fillna:
        infer.append({"class": "Fillna", "kwargs": {"fields_group": "feature"}})
    return {
        "class": "DatasetH", "module_path": "qlib.data.dataset",
        "kwargs": {
            "handler": {
                "class": "DataHandlerLP", "module_path": "qlib.data.dataset.handler",
                "kwargs": {
                    "instruments": {"market": "csi300", "filter_pipe": [FILTER]},
                    "start_time": "2017-01-03", "end_time": "2026-12-18",
                    "data_loader": {"class": "QlibDataLoader", "module_path": "qlib.data.dataset.loader",
                                    "kwargs": {"config": {"feature": [list(fields), list(names)],
                                                          "label": [LABEL[0], LABEL[1]]}}},
                    "infer_processors": infer,
                    "learn_processors": [{"class": "DropnaLabel"},
                                         {"class": "CSRankNorm", "kwargs": {"fields_group": "label"}}],
                },
            },
            "segments": SEGMENTS,
        },
    }


def model_config(model: str, seed: int) -> dict:
    """审计版模型（与冻结包同一份 research_models.py 拷贝）：LGB 全部子种子 = seed；LSTM 统一 seed。"""
    path = str(OUT / "research_models.py")
    if model == "LGB":
        return {"class": "LGBModelAudited", "module_path": path,
                "kwargs": {**LGB_KWARGS, **{k: seed for k in LGB_SUB_SEEDS}}}
    if model == "LSTM":
        return {"class": "LSTMFullEval", "module_path": path, "kwargs": {**LSTM_KWARGS, "seed": seed}}
    raise ValueError(model)


# 任务清单：(特征集, 模型)；LGB 进程依次跑 4 个特征集，LSTM 进程只跑 Alpha360
JOBS = {"lgb": [("Alpha158", "LGB"), ("L2", "LGB"), ("Alpha158_L2", "LGB"), ("Alpha360", "LGB")],
        "lstm": [("Alpha360", "LSTM")]}


def log_event(**kw) -> None:
    """逐事件追加 RUN_LOG.jsonl（只记录进度、耗时、recorder id，不读 OOS 指标）。"""
    kw["time"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(OUT / "RUN_LOG.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(kw, ensure_ascii=False) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", choices=sorted(JOBS), required=True)
    # 只跑指定 seed（逗号分隔）；用于 LSTM 按 seed 拆成并行进程
    ap.add_argument("--seeds", default="")
    # 覆盖 LSTM 的 torch 线程数（并行 5 进程时每进程 2 线程，避免 CPU 超额订阅）
    ap.add_argument("--torch-threads", type=int, default=0)
    # 只跑指定特征集（逗号分隔）；用于宕机后补跑缺失任务
    ap.add_argument("--feature-sets", default="")
    args = ap.parse_args()
    only_fs = set(args.feature_sets.split(",")) if args.feature_sets else None
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else SEEDS
    if args.torch_threads:
        LSTM_KWARGS["torch_num_threads"] = args.torch_threads

    import qlib
    from qlib.utils import init_instance_by_config
    from qlib.workflow import R
    from qlib.workflow.record_temp import SigAnaRecord, SignalRecord

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn",
              exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                           "kwargs": {"uri": "file:" + str(OUT / "mlruns"), "default_exp_name": EXP}})

    for fs, model in JOBS[args.job]:
        if only_fs is not None and fs not in only_fs:
            continue
        t0 = time.time()
        ds_cfg = dataset_config(fs, fillna=(model == "LSTM"))
        dataset = init_instance_by_config(ds_cfg)  # 每个特征集只加载一次数据，5 个 seed 共用
        n_feat = len(feature_config(fs)[0])
        log_event(job=args.job, task=f"{fs}_{model}", event="DATA_READY", n_features=n_feat,
                  seconds=round(time.time() - t0, 1))
        for seed in seeds:
            name = f"{fs}_{model}_seed{seed}"
            t1 = time.time()
            with R.start(experiment_name=EXP, recorder_name=name):
                rec = R.get_recorder()
                m_cfg = model_config(model, seed)
                rec.log_params(feature_set=fs, model=model, seed=seed, n_features=n_feat,
                               model_class=m_cfg["class"], label=LABEL[0][0], segments=json.dumps(SEGMENTS))
                rec.save_objects(**{"task_config.json": {"model": m_cfg, "dataset": ds_cfg}})
                mdl = init_instance_by_config(m_cfg)
                mdl.fit(dataset)
                SignalRecord(model=mdl, dataset=dataset, recorder=rec).generate()
                SigAnaRecord(recorder=rec, ana_long_short=False, ann_scaler=252).generate()
                rid = rec.id
            log_event(job=args.job, task=name, event="DONE", recorder_id=rid, seconds=round(time.time() - t1, 1))
            print(f"[done] {name} {rid} {time.time() - t1:.0f}s", flush=True)
        del dataset


if __name__ == "__main__":
    main()
