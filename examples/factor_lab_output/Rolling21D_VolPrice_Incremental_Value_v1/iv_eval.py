"""
Rolling21D_VolPrice Incremental Value —— 统计定义（协议设计阶段：只定义，不在真实 OOS 上运行）。

研究问题：已知 A_Ridge 预测排序时，B_LSTM 预测排序是否还含有与未来收益（原始复权标签）相关的额外横截面信息。
输入：Alpha 阶段已归档 recorder 的 pred.pkl / label.pkl，经冻结的 protocol_eval.align_and_assert（R06）对齐后的
有效样本（280,384 行 / 939 日）。不训练、不重新生成预测、不改标签与样本。

定义（IV-02 ~ IV-05）：
- 截面百分位（IV-02）：每个 signal_date 在同一有效样本上，对 y=标签、r=Ridge 预测、l=LSTM 预测分别取
  mid-rank 百分位 p = (rank_average − 0.5) / n；并列取平均秩（method="average"）。
  ΔR²、条件 RankIC 都是秩的仿射不变量，百分位的具体线性定义不影响结果。
- 日度 ΔR²（IV-03）：每日 OLS（含截距）基准 y~1+r，扩展 y~1+r+l；ΔR²_t = R²_ext − R²_base。
  闭式：R²_base = ρ_yr²；R²_ext = (ρ_yr² + ρ_yl² − 2ρ_yrρ_ylρ_rl) / (1 − ρ_rl²)（ρ 为当日秩 Pearson 相关）。
- 条件 RankIC（IV-04）：当日 l 对 (1, r) 回归残差 与 y 对 (1, r) 回归残差 的 Pearson 相关，即偏相关
  ρ_yl·r = (ρ_yl − ρ_yrρ_rl) / sqrt((1 − ρ_yr²)(1 − ρ_rl²))。
- 恒等式：ΔR²_t = ρ_yl·r² × (1 − R²_base)。ΔR² 为嵌套 OLS 的样本内增量，恒 ≥ 0；在「l 无增量信息」的零假设下
  其期望约为 1/(n_t − 2)（本 OOS n_t = 294–300 → 约 0.0034），条件 RankIC 在零假设下期望约为 0。
- Newey-West、非重叠、年度：直接调用 Alpha 阶段冻结的 protocol_eval（Bartlett、lag=20、除以 T、
  无修正、无预白化；21 起点步长 21；自然年，2026 截至 11-19 非完整年度）。
- 五 seed 汇总（IV-05）：每 seed 全部指标 → 中位数 / 最小 / 最大 / 正向 seed 数；不挑选 seed，不当独立样本。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ALPHA_PKG = Path(__file__).resolve().parents[1] / "Rolling21D_VolPrice_Spec_v1"
sys.path.insert(0, str(ALPHA_PKG))
import protocol_eval as pe  # noqa: E402  冻结的 Alpha 评价代码（fc099797），只读调用

SEEDS = [0, 1, 2, 3, 4]


def midrank_pct(s: pd.Series) -> pd.Series:
    """IV-02：当日 mid-rank 百分位 (rank_average − 0.5) / n。"""
    return (s.rank(method="average") - 0.5) / len(s)


def normal_score(s: pd.Series) -> pd.Series:
    """备选（仅供方法论审查对照，未被协议采用）：mid-rank 百分位的标准正态分位数 Φ⁻¹(p)。"""
    from scipy.stats import norm

    return pd.Series(norm.ppf(midrank_pct(s).to_numpy()), index=s.index)


def build_panel(ridge_df: pd.DataFrame, lstm_df: pd.DataFrame) -> pd.DataFrame:
    """
    IV-01 衔接：输入两份已通过 R06 的对齐数据（列 pred、label，仅有效标签行）。
    断言键与标签逐行一致后合并为 (y, r, l)；不一致即抛错（停止研究并提交差异报告）。
    """
    assert ridge_df.index.equals(lstm_df.index), "Ridge 与 LSTM 的有效样本键不一致"
    assert np.array_equal(ridge_df["label"].to_numpy(), lstm_df["label"].to_numpy()), "Ridge 与 LSTM 标签不一致"
    return pd.DataFrame({"y": ridge_df["label"], "r": ridge_df["pred"], "l": lstm_df["pred"]}, index=ridge_df.index)


def daily_iv(panel: pd.DataFrame, transform=midrank_pct) -> pd.DataFrame:
    """
    IV-02/03/04：逐日在同一截面上取百分位秩，计算 R²_base、R²_ext、ΔR²、条件 RankIC，
    以及诊断列 n、ρ_rl（Ridge 与 LSTM 排序相关）、零假设期望 1/(n−2)。
    transform 默认 IV-02 百分位；normal_score 仅用于方法论对照。
    """
    rows = {}
    for day, g in panel.groupby(level="datetime"):
        y, r, l = transform(g["y"]), transform(g["r"]), transform(g["l"])
        c = np.corrcoef(np.vstack([y.to_numpy(), r.to_numpy(), l.to_numpy()]))
        ryr, ryl, rrl = c[0, 1], c[0, 2], c[1, 2]
        assert 1 - rrl**2 > 1e-12, f"{day} Ridge 与 LSTM 排序完全共线，扩展模型不可识别"
        r2b = ryr**2
        r2e = (ryr**2 + ryl**2 - 2 * ryr * ryl * rrl) / (1 - rrl**2)
        pcor = (ryl - ryr * rrl) / np.sqrt((1 - ryr**2) * (1 - rrl**2))
        n = len(g)
        rows[day] = {"n": n, "r2_base": r2b, "r2_ext": r2e, "delta_r2": r2e - r2b, "cond_rank_ic": pcor,
                     "rho_ridge_lstm": rrl, "null_expected_delta_r2": 1.0 / (n - 2)}
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index = pd.DatetimeIndex(out.index, name="datetime")
    return out


def lstsq_check(panel: pd.DataFrame, day) -> dict:
    """G1 手工复核：用 numpy lstsq 显式拟合当日两套 OLS 与残差相关，和闭式结果对照。"""
    g = panel.xs(day, level="datetime")
    y, r, l = (midrank_pct(g[k]).to_numpy() for k in ("y", "r", "l"))
    one = np.ones_like(y)

    def r2(X):
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        res = y - X @ beta
        return 1 - (res @ res) / ((y - y.mean()) @ (y - y.mean()))

    xb, xe = np.column_stack([one, r]), np.column_stack([one, r, l])
    res_y = y - xb @ np.linalg.lstsq(xb, y, rcond=None)[0]
    res_l = l - xb @ np.linalg.lstsq(xb, l, rcond=None)[0]
    return {"r2_base": r2(xb), "r2_ext": r2(xe), "delta_r2": r2(xe) - r2(xb),
            "cond_rank_ic": float(np.corrcoef(res_y, res_l)[0, 1])}


def seed_iv_metrics(daily: pd.DataFrame) -> dict:
    """单个 LSTM seed 的全部 IV 指标（IV-03 主、IV-04 辅）及诊断。"""
    d, c = daily["delta_r2"], daily["cond_rank_ic"]
    nw_d, nw_c = pe.newey_west_t(d), pe.newey_west_t(c)
    return {
        "n_days": int(len(daily)),
        "delta_r2": {"mean": float(d.mean()), "median": float(d.median()), "positive_day_share": float((d > 0).mean()),
                     "nw_t": nw_d["t"], "yearly": pe.yearly(d), "non_overlap": pe.non_overlapping(d)},
        "cond_rank_ic": {"mean": float(c.mean()), "icir": pe.icir(c), "nw_t": nw_c["t"], "yearly": pe.yearly(c),
                         "non_overlap": pe.non_overlapping(c)},
        "diagnostics": {"mean_null_expected_delta_r2": float(daily["null_expected_delta_r2"].mean()),
                        "mean_rho_ridge_lstm": float(daily["rho_ridge_lstm"].mean())},
    }


def five_seed_summary(per_seed: dict) -> dict:
    """IV-05：逐 seed 全部报告 + 中位数 / 最小 / 最大 / 正向 seed 数；必须恰为 seed 0–4。"""
    assert sorted(per_seed) == SEEDS, "必须恰好包含 LSTM seed 0–4"

    def agg(f):
        v = np.array([f(per_seed[s]) for s in SEEDS], dtype=float)
        return {"median": float(np.median(v)), "min": float(v.min()), "max": float(v.max()), "n_positive": int((v > 0).sum())}

    return {"per_seed": per_seed,
            "delta_r2_mean": agg(lambda m: m["delta_r2"]["mean"]),
            "delta_r2_nw_t": agg(lambda m: m["delta_r2"]["nw_t"]),
            "cond_rank_ic_mean": agg(lambda m: m["cond_rank_ic"]["mean"]),
            "cond_rank_ic_nw_t": agg(lambda m: m["cond_rank_ic"]["nw_t"])}


def gate_g2_as_specified(summary: dict) -> dict:
    """G2（按指令原文）：中位数平均 ΔR² > 0；≥4 个 seed 平均 ΔR² > 0；ΔR² 的 NW t 中位数 ≥ 2。"""
    c1 = summary["delta_r2_mean"]["median"] > 0
    c2 = summary["delta_r2_mean"]["n_positive"] >= 4
    c3 = summary["delta_r2_nw_t"]["median"] >= 2.0
    return {"c1": c1, "c2": c2, "c3": c3,
            "verdict": "INCREMENTAL_INFORMATION_SUPPORTED" if (c1 and c2 and c3) else "NO_DEMONSTRATED_INCREMENTAL_VALUE"}
