"""
Rolling21D_VolPrice_Training_Protocol_Freeze_v1 —— 生成 qrun workflow 配置并做静态校验（不实例化、不运行任何模型）。

产物：
- workflows/*.yaml：A_Ridge（1 个）、A_LightGBM（种子 0~4）、B_LSTM（种子 0~4），dataset 段逐字复用已冻结的
  experiment_A/B_dataset_config.json；record 只含 SignalRecord + SigAnaRecord（Alpha 阶段，无 PortAnaRecord）。
- PROTOCOL_FINGERPRINTS.json：配置、研究模型代码、Qlib 原生依赖源码的 sha256 与库版本。
- PROTOCOL_STATIC_CHECKS.json：yaml 可解析、类可导入、kwargs 与构造函数签名匹配、dataset 与冻结配置一致、
  全样本批次切分覆盖率（纯函数测试）。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/build_protocol_configs_v1.py
"""

from __future__ import annotations

import hashlib
import inspect
import json
import subprocess
from pathlib import Path

import yaml

OUT_DIR = Path(__file__).resolve().parent
WF_DIR = OUT_DIR / "workflows"
QLIB_ROOT = OUT_DIR.parents[2]
SEEDS = [0, 1, 2, 3, 4]  # 预注册种子；不按任何段的表现挑选种子
RESEARCH_MODELS = str(OUT_DIR / "research_models.py")

# 实验 A：Ridge（可解释线性基准）。alpha 固定 1.0，不搜参；只用 train 拟合（include_valid=False）
A_RIDGE = {"class": "LinearModel", "module_path": "qlib.contrib.model.linear",
           "kwargs": {"estimator": "ridge", "alpha": 1.0, "fit_intercept": True, "include_valid": False}}

# 实验 A：LightGBM。超参数逐字取自 Qlib 官方 Alpha158 基准（同为 DropnaLabel + CSRankNorm 标签），不搜参；
# 不补 bagging_freq（Alpha158 原配置未设置 → 默认 0 → subsample 行采样不生效，保持与原基准一致）；
# num_threads=1：本地 LGBModel 在 macOS 上强制为 1（源码），yaml 写明实际生效值；deterministic + force_row_wise 保证可复现
A_LGB_BASE = {"loss": "mse", "colsample_bytree": 0.8879, "learning_rate": 0.2, "subsample": 0.8789,
              "lambda_l1": 205.6999, "lambda_l2": 580.9768, "max_depth": 8, "num_leaves": 210,
              "num_threads": 1, "deterministic": True, "force_row_wise": True,
              "early_stopping_rounds": 50, "num_boost_round": 1000}
# 显式子种子：全部等于 seed，使随机过程可静态核验（LightGBM 中显式子种子优先于由 seed 派生的值）
LGB_SUB_SEEDS = ["data_random_seed", "feature_fraction_seed", "bagging_seed", "drop_seed", "extra_seed", "objective_seed"]

# 实验 B：LSTM。超参数逐字取自 Qlib 官方 Alpha360 基准（d_feat=6 序列输入、CSRankNorm 标签），不搜参；
# torch_num_threads 固定为 4（本机 PyTorch 默认值），由研究子类设置并开启确定性算法
B_LSTM_BASE = {"d_feat": 6, "hidden_size": 64, "num_layers": 2, "dropout": 0.0, "n_epochs": 200, "lr": 1e-3,
               "early_stop": 20, "batch_size": 800, "metric": "loss", "loss": "mse", "optimizer": "adam", "GPU": 0,
               "torch_num_threads": 4}

RECORDS = [
    {"class": "SignalRecord", "module_path": "qlib.workflow.record_temp", "kwargs": {"model": "<MODEL>", "dataset": "<DATASET>"}},
    {"class": "SigAnaRecord", "module_path": "qlib.workflow.record_temp", "kwargs": {"ana_long_short": False, "ann_scaler": 252}},
]

# 指纹覆盖的 Qlib 原生源码（模型、数据集、处理器、过滤器、记录器）
NATIVE_SOURCES = [
    "qlib/contrib/model/linear.py", "qlib/contrib/model/gbdt.py", "qlib/contrib/model/pytorch_lstm.py",
    "qlib/contrib/model/pytorch_gru.py", "qlib/contrib/model/pytorch_tcn.py", "qlib/data/dataset/__init__.py",
    "qlib/data/dataset/handler.py", "qlib/data/dataset/processor.py", "qlib/data/dataset/loader.py",
    "qlib/data/filter.py", "qlib/data/ops.py", "qlib/workflow/record_temp.py",
]


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def workflow(model: dict, dataset: dict) -> dict:
    """qrun 配置：qlib_init（实验记录写入本包 mlruns）+ task（model / dataset / record）。"""
    return {
        "qlib_init": {
            "provider_uri": "~/.qlib/qlib_data/cn_data",
            "region": "cn",
            "exp_manager": {
                "class": "MLflowExpManager",
                "module_path": "qlib.workflow.expm",
                "kwargs": {"uri": "file:" + str(OUT_DIR / "mlruns"), "default_exp_name": "Rolling21D_VolPrice_v1"},
            },
        },
        "task": {"model": model, "dataset": dataset, "record": RECORDS},
    }


def main() -> None:
    from qlib.utils import get_module_by_module_path

    import sys

    sys.path.insert(0, str(OUT_DIR))
    from research_models import iter_full_batches  # noqa: E402

    WF_DIR.mkdir(exist_ok=True)
    ds = {k: json.loads((OUT_DIR / f"experiment_{k}_dataset_config.json").read_text(encoding="utf-8")) for k in ("A", "B")}

    plans = {"A_Ridge": workflow(A_RIDGE, ds["A"])}
    for s in SEEDS:
        plans[f"A_LightGBM_seed{s}"] = workflow(
            {"class": "LGBModelAudited", "module_path": RESEARCH_MODELS,
             "kwargs": {**A_LGB_BASE, "seed": s, **{k: s for k in LGB_SUB_SEEDS}}},
            ds["A"],
        )
        plans[f"B_LSTM_seed{s}"] = workflow(
            {"class": "LSTMFullEval", "module_path": RESEARCH_MODELS, "kwargs": {**B_LSTM_BASE, "seed": s}}, ds["B"]
        )

    checks: dict = {"workflows": {}}
    for name, cfg in plans.items():
        path = WF_DIR / f"{name}.yaml"
        path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        back = yaml.safe_load(path.read_text(encoding="utf-8"))
        m = back["task"]["model"]
        cls = getattr(get_module_by_module_path(m["module_path"]), m["class"])  # 只导入类，不实例化
        try:
            inspect.signature(cls.__init__).bind(None, **m["kwargs"])
            # 研究子类：剔除子类自有参数后，再对原生父类构造函数签名做严格匹配
            native = [c for c in cls.__mro__ if c.__module__.startswith("qlib.contrib.model")][0]
            inspect.signature(native.__init__).bind(None, **{k: v for k, v in m["kwargs"].items() if k != "torch_num_threads"})
            sig_ok = True
        except TypeError:
            sig_ok = False
        exp = "A" if name.startswith("A_") else "B"
        rec_ok = all(hasattr(get_module_by_module_path(r["module_path"]), r["class"]) for r in back["task"]["record"])
        checks["workflows"][name] = {
            "yaml_roundtrip_identical": back == json.loads(json.dumps(cfg)),
            "model_class_importable": True,
            "model_kwargs_match_signature": sig_ok,
            "dataset_identical_to_frozen_config": back["task"]["dataset"] == ds[exp],
            "records": [r["class"] for r in back["task"]["record"]],
            "records_importable": rec_ok,
            "no_port_ana_record": all(r["class"] != "PortAnaRecord" for r in back["task"]["record"]),
        }

    # 全样本批次切分（纯函数测试，不涉及模型）：覆盖率与最后一批大小
    batch_tests = {}
    for n in (344674, 66009, 280736, 1, 801, 1601):
        for bs in (800, 2000):
            spans = list(iter_full_batches(n, bs))
            covered = sum(e - b for b, e in spans)
            batch_tests[f"n{n}_bs{bs}"] = {"covered": covered, "full_coverage": covered == n, "last_batch": spans[-1][1] - spans[-1][0]}
    checks["iter_full_batches"] = batch_tests
    # R01：LightGBM 参数传递路径与实际生效值静态审计（yaml kwargs → LGBModel.__init__ → self.params → lgb.train）
    from lightgbm.basic import _ConfigAliases
    from qlib.contrib.model.gbdt import LGBModel

    init_src = inspect.getsource(LGBModel.__init__)
    fit_src = inspect.getsource(LGBModel.fit)
    lgb_kwargs = {k: v for k, v in plans["A_LightGBM_seed0"]["task"]["model"]["kwargs"].items()
                  if k not in ("loss", "early_stopping_rounds", "num_boost_round")}
    canon = {}
    for k in lgb_kwargs:
        names = [c for c in ("seed", "bagging_fraction", "bagging_freq", "feature_fraction", "lambda_l1", "lambda_l2",
                             "num_threads", "data_random_seed", "feature_fraction_seed", "bagging_seed", "drop_seed",
                             "extra_seed", "objective_seed", "deterministic", "force_row_wise", "learning_rate",
                             "num_leaves", "max_depth") if k in _ConfigAliases.get(c)]
        canon[k] = names[0] if names else k
    checks["R01_lightgbm"] = {
        "path_kwargs_into_params": "self.params.update(kwargs)" in init_src,
        "path_params_into_lgb_train": "lgb.train(\n            self.params" in fit_src,
        "darwin_forces_num_threads_1": 'self.params["num_threads"] = 1' in init_src,
        "yaml_key_to_canonical": canon,
        "duplicate_canonical_keys": sorted({c for c in canon.values() if list(canon.values()).count(c) > 1}),
        "bagging_freq_set": any(c == "bagging_freq" for c in canon.values()),
        "row_bagging_effective": False,  # 官方文档：bagging_freq 缺省 0，bagging 仅在 bagging_freq>0 且 bagging_fraction<1 时生效
        "feature_fraction_effective": lgb_kwargs.get("colsample_bytree", 1.0) < 1.0,
        "explicit_sub_seeds_equal_seed": all(lgb_kwargs.get(k) == lgb_kwargs["seed"] for k in LGB_SUB_SEEDS),
        "sub_seeds_differ_across_runs": len({plans[f"A_LightGBM_seed{s}"]["task"]["model"]["kwargs"]["data_random_seed"] for s in SEEDS}) == len(SEEDS),
    }

    # R02：LSTM 随机过程静态核验（原生源码 + 研究子类源码）
    import research_models as rm
    from qlib.contrib.model import pytorch_lstm

    lstm_src = inspect.getsource(pytorch_lstm)
    lstm_init = inspect.getsource(pytorch_lstm.LSTM.__init__)
    mixin_init = inspect.getsource(rm.FullEvalMixin.__init__)
    mixin_fit = inspect.getsource(rm.FullEvalMixin.fit)
    checks["R02_lstm"] = {
        # 原生 __init__：先播种 numpy / torch，再构建网络 → 每个 seed 一次独立初始化
        "native_seeds_before_net_build": lstm_init.find("torch.manual_seed(self.seed)") < lstm_init.find("self.lstm_model = LSTMModel"),
        "native_np_seed_in_init": "np.random.seed(self.seed)" in lstm_init,
        "native_batch_shuffle_uses_np_random": "np.random.shuffle(indices)" in lstm_src,
        "native_uses_dataloader": "DataLoader" in lstm_src,
        "native_uses_python_random": "import random" in lstm_src,
        "subclass_python_random_seeded": "random.seed(seed)" in mixin_init,
        "subclass_torch_threads_fixed": "torch.set_num_threads" in mixin_init,
        "subclass_deterministic_algorithms": "torch.use_deterministic_algorithms(True)" in mixin_init,
        "subclass_reseeds_numpy_at_fit": "np.random.seed(self.seed)" in mixin_fit,
        "dropout": plans["B_LSTM_seed0"]["task"]["model"]["kwargs"]["dropout"],
        "seeds_distinct_across_runs": len({plans[f"B_LSTM_seed{s}"]["task"]["model"]["kwargs"]["seed"] for s in SEEDS}) == len(SEEDS),
    }

    checks["all_pass"] = all(
        v["yaml_roundtrip_identical"] and v["model_kwargs_match_signature"] and v["dataset_identical_to_frozen_config"]
        and v["records_importable"] and v["no_port_ana_record"]
        for v in checks["workflows"].values()
    ) and all(t["full_coverage"] for t in batch_tests.values()) and all(
        checks["R01_lightgbm"][k] for k in ("path_kwargs_into_params", "path_params_into_lgb_train",
                                            "explicit_sub_seeds_equal_seed", "sub_seeds_differ_across_runs")
    ) and not checks["R01_lightgbm"]["duplicate_canonical_keys"] and all(
        checks["R02_lstm"][k] for k in ("native_seeds_before_net_build", "native_np_seed_in_init",
                                        "native_batch_shuffle_uses_np_random", "subclass_python_random_seeded",
                                        "subclass_torch_threads_fixed", "subclass_deterministic_algorithms",
                                        "subclass_reseeds_numpy_at_fit", "seeds_distinct_across_runs")
    ) and not checks["R02_lstm"]["native_uses_dataloader"]

    # 指纹
    import lightgbm
    import sklearn
    import torch

    git = lambda *a: subprocess.run(["git", "-C", str(QLIB_ROOT), *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    fp = {
        "qlib_git_commit": git("rev-parse", "HEAD"),
        "qlib_native_sources_dirty": bool(git("status", "--porcelain", "--", *NATIVE_SOURCES)),
        "versions": {"lightgbm": lightgbm.__version__, "torch": torch.__version__, "sklearn": sklearn.__version__},
        "files": {
            **{p.name: sha256_file(p) for p in sorted(WF_DIR.glob("*.yaml"))},
            "research_models.py": sha256_file(OUT_DIR / "research_models.py"),
            "protocol_eval.py": sha256_file(OUT_DIR / "protocol_eval.py"),
            "oos_eval_reference.csv.gz": sha256_file(OUT_DIR / "oos_eval_reference.csv.gz"),
            "experiment_A_dataset_config.json": sha256_file(OUT_DIR / "experiment_A_dataset_config.json"),
            "experiment_B_dataset_config.json": sha256_file(OUT_DIR / "experiment_B_dataset_config.json"),
        },
        "native_sources": {s: sha256_file(QLIB_ROOT / s) for s in NATIVE_SOURCES},
    }
    (OUT_DIR / "PROTOCOL_STATIC_CHECKS.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "PROTOCOL_FINGERPRINTS.json").write_text(json.dumps(fp, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"all_pass": checks["all_pass"], "n_workflows": len(plans), "fp": {k: v for k, v in fp.items() if k != "native_sources"}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
