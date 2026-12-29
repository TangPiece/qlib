"""
Incremental Value Method Revision v2 —— 候选统计量定义（逐日横截面，向量化：输入形状 (D, n)，每行一个信号日）。

本轮只在合成数据上使用；禁止用于真实 OOS 预测 / 标签。

记号：y = 未来收益，r = Ridge 预测，l = LSTM 预测；每日在同一有效样本上变换。
秩变换（固定）：
- 百分位 P = (rank_average − 0.5) / n，并列取平均秩；
- 正态分数 N = Φ⁻¹(P)；P ∈ [0.5/n, 1 − 0.5/n]，n=300 时 |N| ≤ 2.94，无需截尾。

候选方法（日度统计量）：
- M0_DR2_PCT_INS：百分位秩，嵌套 OLS 样本内 ΔR²（v1 原 G2 统计量，仅描述性）
- M1_CP_LIN_INS ：百分位秩，对 (1, r) 线性残差化，样本内偏相关（v1 R-CP）
- M2_CN_LIN_INS ：正态分数秩，线性残差化，样本内偏相关（v1 R-CN）
- M3_CN_LIN_CF  ：正态分数秩，线性残差化，5 折交叉拟合
- M4_CN_CUB_INS ：正态分数秩，对 (1, r, r², r³) 三次多项式残差化（固定 3 次、无节点、无搜索），样本内
- M5_CN_CUB_CF  ：正态分数秩，三次多项式残差化，5 折交叉拟合
- M6_CP_LIN_CF  ：百分位秩，线性残差化，5 折交叉拟合
交叉拟合（固定）：当日股票按 instrument 代码排序后位置 mod 5 分折（与收益、预测无关，不用其他交易日信息）；
对每折 k，只用其余 4 折估计 y~f(r) 与 l~g(r)，在第 k 折上取残差；5 折残差合并后求 Pearson 相关 = 当日统计量。
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm, rankdata

N_FOLDS = 5
CUBIC_DEGREE = 3
METHODS = ["M0_DR2_PCT_INS", "M1_CP_LIN_INS", "M2_CN_LIN_INS", "M3_CN_LIN_CF",
           "M4_CN_CUB_INS", "M5_CN_CUB_CF", "M6_CP_LIN_CF"]


def pct_rank(a: np.ndarray, assume_no_ties: bool = False) -> np.ndarray:
    """逐行 mid-rank 百分位；assume_no_ties=True 时用 argsort 快速路径（仅限连续合成数据，结果与平均秩相同）。"""
    n = a.shape[1]
    rk = a.argsort(axis=1).argsort(axis=1) + 1.0 if assume_no_ties else rankdata(a, axis=1, method="average")
    return (rk - 0.5) / n


def normal_score(p: np.ndarray) -> np.ndarray:
    """正态分数 Φ⁻¹(P)。"""
    return norm.ppf(p)


def _corr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """逐行 Pearson 相关。"""
    a = a - a.mean(1, keepdims=True)
    b = b - b.mean(1, keepdims=True)
    return (a * b).sum(1) / np.sqrt((a * a).sum(1) * (b * b).sum(1))


def delta_r2(y, r, l) -> np.ndarray:
    """样本内嵌套 OLS ΔR²（闭式）。"""
    ryr, ryl, rrl = _corr(y, r), _corr(y, l), _corr(r, l)
    return (ryr**2 + ryl**2 - 2 * ryr * ryl * rrl) / (1 - rrl**2) - ryr**2


def partial_corr_lin(y, r, l) -> np.ndarray:
    """样本内线性偏相关（闭式，等价于对 (1, r) 残差化后的相关）。"""
    ryr, ryl, rrl = _corr(y, r), _corr(y, l), _corr(r, l)
    return (ryl - ryr * rrl) / np.sqrt((1 - ryr**2) * (1 - rrl**2))


def _design(r: np.ndarray, degree: int) -> np.ndarray:
    """多项式设计矩阵 (D, n, degree+1)：1, r, …, r^degree。"""
    return np.stack([r**k for k in range(degree + 1)], axis=2)


def _fit_predict(x_tr, t_tr, x_te):
    """逐日批量 OLS：x_tr (D, m, p)，t_tr (D, m, 2)（y 与 l 两个目标）→ 在 x_te 上的拟合值 (D, k, 2)。"""
    xtx = np.einsum("dmp,dmq->dpq", x_tr, x_tr)
    xty = np.einsum("dmp,dmt->dpt", x_tr, t_tr)
    beta = np.linalg.solve(xtx, xty)
    return np.einsum("dkp,dpt->dkt", x_te, beta)


def partial_corr_insample(y, r, l, degree: int) -> np.ndarray:
    """样本内多项式残差化后的残差相关。"""
    x = _design(r, degree)
    t = np.stack([y, l], axis=2)
    res = t - _fit_predict(x, t, x)
    return _corr(res[..., 0], res[..., 1])


def partial_corr_crossfit(y, r, l, degree: int, n_folds: int = N_FOLDS) -> np.ndarray:
    """5 折交叉拟合残差相关；列顺序视为按 instrument 代码排序，折号 = 列位置 mod n_folds。"""
    n = y.shape[1]
    fold = np.arange(n) % n_folds
    x = _design(r, degree)
    t = np.stack([y, l], axis=2)
    res = np.empty_like(t)
    for k in range(n_folds):
        te, tr = fold == k, fold != k
        res[:, te, :] = t[:, te, :] - _fit_predict(x[:, tr, :], t[:, tr, :], x[:, te, :])
    return _corr(res[..., 0], res[..., 1])


def all_methods(yp, rp, lp, yn, rn, ln) -> dict:
    """给定百分位秩 (yp, rp, lp) 与正态分数 (yn, rn, ln)，返回全部候选方法的日度统计量。"""
    return {
        "M0_DR2_PCT_INS": delta_r2(yp, rp, lp),
        "M1_CP_LIN_INS": partial_corr_lin(yp, rp, lp),
        "M2_CN_LIN_INS": partial_corr_lin(yn, rn, ln),
        "M3_CN_LIN_CF": partial_corr_crossfit(yn, rn, ln, 1),
        "M4_CN_CUB_INS": partial_corr_insample(yn, rn, ln, CUBIC_DEGREE),
        "M5_CN_CUB_CF": partial_corr_crossfit(yn, rn, ln, CUBIC_DEGREE),
        "M6_CP_LIN_CF": partial_corr_crossfit(yp, rp, lp, 1),
    }
