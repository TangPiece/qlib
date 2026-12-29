"""
Rolling21D_VolPrice 研究用模型（训练协议 v1，Revision 后）。

在 Qlib 原生模型之上只做工程修正与审计记录，模型结构、损失、优化器、超参数均不变：
1. FullEvalMixin（LSTM / GRU / TCN）：
   - test_epoch（valid 早停）保留最后不满批次、按样本数加权 → 早停指标覆盖全部 valid 有效标签样本；
   - predict 每批 np.atleast_1d → 消除单样本批次 squeeze 成 0 维的 concatenate 报错；
   - fit / predict 前断言无 NaN（禁止静默填补 / 删行），predict 后断言预测行数 = infer 行数；
   - 随机性控制：Python random / NumPy / PyTorch CPU 均用同一 seed；fit 开始时重新播种 NumPy（消除数据加载阶段
     对全局 RNG 的潜在消耗）；固定 torch 线程数并开启 torch.use_deterministic_algorithms；
   - 每个 seed 落盘 seed_audit.pkl：种子、线程、最优 epoch、最优 valid 指标、实际 epoch 数、参数 sha256。
2. LGBModelAudited：原生 LGBModel 训练逻辑不变，fit 后把 LightGBM 实际生效参数（模型文本 parameters 段，
   含各子种子、bagging_freq、feature_fraction、num_threads）、最优轮次、模型文本 sha256 落盘 seed_audit.pkl。
通过 qrun yaml 的 module_path 指向本文件引用。
"""

from __future__ import annotations

import hashlib
import json
import random
from typing import Iterator, Text, Tuple, Union

import numpy as np
import pandas as pd
import torch

from qlib.contrib.model.gbdt import LGBModel
from qlib.contrib.model.pytorch_gru import GRU
from qlib.contrib.model.pytorch_lstm import LSTM
from qlib.contrib.model.pytorch_tcn import TCN
from qlib.data.dataset import DatasetH
from qlib.data.dataset.handler import DataHandlerLP
from qlib.workflow import R


def iter_full_batches(n: int, batch_size: int) -> Iterator[Tuple[int, int]]:
    """按固定顺序切分 [0, n)，保留最后一个不满批次；返回 (begin, end)，保证覆盖全部 n 个样本。"""
    for begin in range(0, n, batch_size):
        yield begin, min(begin + batch_size, n)


def _save_seed_audit(payload: dict) -> None:
    """把逐 seed 审计信息写入当前 recorder（qrun 内必有活动 recorder）：pickle artifact + 扁平化 params。"""
    rec = R.get_recorder()
    rec.save_objects(**{"seed_audit.pkl": payload})
    rec.log_params(**{f"audit_{k}": v for k, v in payload.items() if isinstance(v, (int, float, str, bool))})


class FullEvalMixin:
    """
    覆写 __init__ / fit / test_epoch / predict 的混入类。
    _net_attr：原生模型中网络对象的属性名（lstm_model / gru_model / tcn_model）。
    torch_num_threads：固定 PyTorch CPU 线程数（浮点归约顺序依赖线程数）。
    """

    _net_attr: str = ""

    def __init__(self, torch_num_threads: int = 4, **kwargs):
        seed = kwargs.get("seed")
        if seed is None:
            raise ValueError("训练协议要求显式 seed")
        torch.set_num_threads(int(torch_num_threads))
        torch.use_deterministic_algorithms(True)
        random.seed(seed)  # Python random：原生代码路径未使用，仍统一播种
        self.torch_num_threads = int(torch_num_threads)
        # 原生 __init__ 内：np.random.seed(seed) + torch.manual_seed(seed) 后才构建网络 → 初始化权重由 seed 决定
        super().__init__(**kwargs)

    def _net(self) -> torch.nn.Module:
        return getattr(self, self._net_attr)

    @staticmethod
    def _assert_no_nan(df: pd.DataFrame, what: str) -> None:
        """协议要求：进入模型的数据不得含 NaN，出现即报错，不填补、不删行。"""
        n_nan = int(df.isna().to_numpy().sum())
        if n_nan:
            raise ValueError(f"{what} 含 {n_nan} 个 NaN：训练协议禁止静默填补或删行")

    def _param_sha256(self) -> str:
        """网络参数指纹：按 state_dict 键序拼接各张量字节后取 sha256。"""
        h = hashlib.sha256()
        for k, v in self._net().state_dict().items():
            h.update(k.encode())
            h.update(v.detach().cpu().contiguous().numpy().tobytes())
        return h.hexdigest()

    def fit(self, dataset: DatasetH, evals_result=None, save_path=None):
        """断言 train/valid 无 NaN → 重新播种 NumPy（batch 打乱序列只由 seed 决定）→ 原生 fit → 落盘逐 seed 审计。"""
        for seg in ("train", "valid"):
            df = dataset.prepare(seg, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
            self._assert_no_nan(df, f"{seg} 段 learn 数据")
        np.random.seed(self.seed)
        init_sha = self._param_sha256()
        if evals_result is None:
            evals_result = {}
        out = super().fit(dataset, evals_result=evals_result, save_path=save_path)
        valid_curve = list(evals_result.get("valid", []))
        _save_seed_audit(
            {
                "model": type(self).__name__,
                "seed": int(self.seed),
                "numpy_seed": int(self.seed),
                "torch_seed": int(self.seed),
                "python_random_seed": int(self.seed),
                "torch_num_threads": self.torch_num_threads,
                "torch_deterministic_algorithms": bool(torch.are_deterministic_algorithms_enabled()),
                "device": str(self.device),
                "epochs_run": len(valid_curve),
                "best_epoch": int(np.argmax(valid_curve)) if valid_curve else -1,
                "best_valid_metric": float(np.max(valid_curve)) if valid_curve else float("nan"),
                "valid_eval_rows": int(getattr(self, "last_eval_rows", -1)),
                "init_param_sha256": init_sha,
                "final_param_sha256": self._param_sha256(),
                "valid_curve": valid_curve,
            }
        )
        return out

    def test_epoch(self, data_x: pd.DataFrame, data_y: pd.DataFrame):
        """
        与原生相同的 loss / metric，但覆盖全部样本：保留最后不满批次，并按批次样本数加权平均，
        使结果等于全样本上的指标（原生是丢弃尾批后各批等权平均）。
        """
        x_values = data_x.values
        y_values = np.atleast_1d(np.squeeze(data_y.values))
        net = self._net()
        net.eval()
        losses, scores, weights = [], [], []
        for b, e in iter_full_batches(len(x_values), self.batch_size):
            feature = torch.from_numpy(x_values[b:e]).float().to(self.device)
            label = torch.from_numpy(y_values[b:e]).float().to(self.device)
            with torch.no_grad():
                pred = net(feature).reshape(-1)
                losses.append(self.loss_fn(pred, label).item())
                scores.append(self.metric_fn(pred, label).item())
            weights.append(e - b)
        # 覆盖率断言：早停指标必须基于全部样本
        assert sum(weights) == len(x_values), "test_epoch 未覆盖全部样本"
        self.last_eval_rows = int(sum(weights))
        return float(np.average(losses, weights=weights)), float(np.average(scores, weights=weights))

    def predict(self, dataset: DatasetH, segment: Union[Text, slice] = "test"):
        """逐批预测（不丢样本）；每批输出 atleast_1d；断言输入无 NaN 且预测行数 = infer 行数。"""
        if not self.fitted:
            raise ValueError("model is not fitted yet!")
        x_test = dataset.prepare(segment, col_set="feature", data_key=DataHandlerLP.DK_I)
        self._assert_no_nan(x_test, f"{segment} 段 infer 特征")
        x_values = x_test.values
        net = self._net()
        net.eval()
        preds = []
        for b, e in iter_full_batches(len(x_values), self.batch_size):
            x_batch = torch.from_numpy(x_values[b:e]).float().to(self.device)
            with torch.no_grad():
                preds.append(np.atleast_1d(net(x_batch).detach().cpu().numpy()))
        out = np.concatenate(preds)
        assert len(out) == len(x_test), "预测行数与 infer 行数不一致"
        return pd.Series(out, index=x_test.index)


class LSTMFullEval(FullEvalMixin, LSTM):
    """Qlib 原生 LSTM + 全样本早停评估 / 安全预测 / 随机性控制与逐 seed 审计。"""

    _net_attr = "lstm_model"


class GRUFullEval(FullEvalMixin, GRU):
    """Qlib 原生 GRU + 同上（原生 fit 内 dropna 因前置断言必为空操作）。"""

    _net_attr = "gru_model"


class TCNFullEval(FullEvalMixin, TCN):
    """Qlib 原生 TCN + 同上。"""

    _net_attr = "tcn_model"


def parse_lgb_parameters(model_str: str) -> dict:
    """解析 LightGBM 模型文本中的 parameters 段（形如 [name: value]），得到实际生效参数。"""
    out, inside = {}, False
    for line in model_str.splitlines():
        if line.strip() == "parameters:":
            inside = True
            continue
        if inside:
            if line.strip() == "end of parameters":
                break
            s = line.strip()
            if s.startswith("[") and s.endswith("]") and ": " in s:
                k, v = s[1:-1].split(": ", 1)
                out[k] = v
    return out


class LGBModelAudited(LGBModel):
    """原生 LGBModel（训练逻辑不变）+ fit 后落盘实际生效参数、最优轮次与模型指纹。"""

    def fit(self, dataset: DatasetH, **kwargs):
        out = super().fit(dataset, **kwargs)
        model_str = self.model.model_to_string()
        eff = parse_lgb_parameters(model_str)
        keys = ["seed", "data_random_seed", "feature_fraction_seed", "bagging_seed", "drop_seed", "extra_seed",
                "objective_seed", "bagging_freq", "bagging_fraction", "feature_fraction", "num_threads",
                "deterministic", "force_row_wise", "bin_construct_sample_cnt", "learning_rate", "num_leaves",
                "max_depth", "lambda_l1", "lambda_l2"]
        _save_seed_audit(
            {
                "model": type(self).__name__,
                "seed": int(self.params.get("seed", -1)),
                "requested_params": {k: v for k, v in self.params.items()},
                "effective_params": {k: eff.get(k) for k in keys},
                "effective_params_all": eff,
                "best_iteration": int(self.model.best_iteration),
                "num_trees": int(self.model.num_trees()),
                "model_sha256": hashlib.sha256(model_str.encode()).hexdigest(),
            }
        )
        return out
