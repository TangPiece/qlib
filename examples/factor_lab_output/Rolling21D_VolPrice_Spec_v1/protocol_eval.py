"""
Rolling21D_VolPrice 训练协议 v1 —— 评价指标定义与对齐断言（预注册；本模块只定义，不在协议阶段对真实预测运行）。

输入只来自 Qlib recorder 落盘的 pred.pkl（SignalRecord 预测）与 label.pkl（SignalRecord 以 DK_R 取的原始复权标签），
以及冻结的 OOS 评价参照（oos_eval_reference.csv.gz）。不重算 Alpha、不回测。

定义：
- 日度 Rank IC：每个信号日，对有效标签样本计算 Spearman(pred, label)（= 两者截面秩的 Pearson 相关，平均秩处理并列）。
- ICIR：日度 Rank IC 均值 / 标准差（ddof=1），不年化。
- Newey-West t（R04）：输入日度 Rank IC 序列 r_1..r_T；e_t = r_t − mean；γ_j = (1/T)·Σ_{t=j+1..T} e_t·e_{t−j}；
  Bartlett 权重 w_j = 1 − j/(L+1)，L = 20 固定；LRV = γ_0 + 2·Σ_{j=1..L} w_j·γ_j；SE = sqrt(LRV / T)；t = mean / SE。
  不做有限样本自由度修正（除以 T 而非 T−1），不做预白化，不自动选 lag。
- 非重叠 Rank IC（R05，NON_OVERLAPPING_RANK_IC_ROBUSTNESS_DIAGNOSTIC）：OOS 939 个信号日按时间排序编号 0..938；
  起点 k = 0..20，取编号 k, k+21, k+42, …（相邻样本日的标签区间 [T+1, T+21] 互不重叠）；每个起点求 Rank IC 均值 m_k；
  报告 21 个 m_k 的均值、最小值、最大值及各起点样本日数。仅作稳健性诊断，不作独立样本或额外显著性检验。
- 年度 Rank IC：按信号日所在自然年分组的日度 Rank IC 均值。
- 模型汇总（R03）：每个 seed 分别计算全部指标；模型汇总值 = 5 个 seed 各指标的中位数（Rank IC 均值、NW t、ICIR、
  非重叠均值）；年度指标逐 seed 报告并给中位数。不按 OOS 选择任何单个 seed。
- B 优于 A（预注册三条件同时满足）：median(B Rank IC 均值) > median(A Rank IC 均值)；五组同编号 seed 比较中
  B > A 至少 4/5；median(B NW t) ≥ 2。
- 同编号 seed 比较（Final Protocol Clarification）：A_LightGBM seed=k 与 B_LSTM seed=k 的随机过程不同
  （分箱抽样 + 列采样 vs 权重初始化 + batch 打乱），相同整数 seed 不构成匹配实验对。4/5 只是预注册的
  方向一致性描述：不称为配对统计检验，不解释为统计显著性，不据此计算任何配对检验。
- 完整报告：A_LightGBM 5 个 seed、B_LSTM 5 个 seed、A_Ridge 逐个报告全部指标，并附 5 个 seed 中位数；
  禁止只报告中位数。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

NW_LAG = 20  # 固定 lag，禁止依据 OOS 结果调整
H = 21  # 标签跨度（非重叠抽样步长）
EXPECTED = {"pred_rows": 280736, "valid_label_rows": 280384, "invalid_label_rows": 352, "signal_days": 939}
REF_PATH = Path(__file__).resolve().parent / "oos_eval_reference.csv.gz"


def load_reference(path: Path = REF_PATH) -> pd.DataFrame:
    """读取冻结的 OOS 评价参照：索引 (datetime, instrument)，列 label（float32 原值，NaN 为无效）、label_valid。"""
    ref = pd.read_csv(path, parse_dates=["datetime"], dtype={"instrument": str})
    ref = ref.set_index(["datetime", "instrument"]).sort_index()
    ref["label"] = ref["label"].astype("float32")
    return ref


def _as_series(x) -> pd.Series:
    """recorder 中 pred / label 可能是单列 DataFrame，统一为 Series 并按索引排序。"""
    s = x.iloc[:, 0] if isinstance(x, pd.DataFrame) else x
    s = s.copy()
    s.index = s.index.set_names(["datetime", "instrument"])
    return s.sort_index()


def align_and_assert(pred, label, ref: pd.DataFrame, expected: dict = EXPECTED) -> pd.DataFrame:
    """
    R06 对齐断言（任一不满足即抛 AssertionError）：
    1) pred、label 键唯一（无重复 instrument × signal_date）；
    2) pred 行数 = 280,736，且键集合 = 参照键集合；pred 无 NaN；
    3) label 键 = pred 键（逐行对齐），label 数值与冻结参照逐行相同（float32 比较，NaN 位置相同）→ 无错位；
    4) 无效标签恰为 352 行，剔除后最终评价样本恰为 280,384 行，且键集合 = 参照有效键集合；
    5) 每日有效截面数量与参照逐日相同（939 天）。
    返回对齐后的评价数据（列 pred、label，仅有效标签行）及每日截面数量（attrs["daily_counts"]）。
    """
    p, l = _as_series(pred), _as_series(label)
    assert p.index.is_unique, "pred 存在重复键"
    assert l.index.is_unique, "label 存在重复键"
    assert len(p) == expected["pred_rows"], f"pred 行数 {len(p)} ≠ {expected['pred_rows']}"
    assert p.index.equals(ref.index), "pred 键集合与冻结参照不一致"
    assert not p.isna().any(), "pred 含 NaN"
    assert l.index.equals(p.index), "label 与 pred 键不对齐"
    lv = l.astype("float32").to_numpy()
    assert np.array_equal(lv, ref["label"].to_numpy(), equal_nan=True), "label 数值与冻结参照不一致（疑似错位）"
    valid = ~np.isnan(lv)
    assert int((~valid).sum()) == expected["invalid_label_rows"], "无效标签行数不符"
    df = pd.DataFrame({"pred": p.to_numpy(), "label": lv}, index=p.index)[valid]
    assert len(df) == expected["valid_label_rows"], "最终评价样本行数不符"
    assert df.index.equals(ref.index[ref["label_valid"].to_numpy().astype(bool)]), "评价样本键集合与参照不一致"
    counts = df.groupby(level="datetime").size()
    ref_counts = ref[ref["label_valid"].astype(bool)].groupby(level="datetime").size()
    assert len(counts) == expected["signal_days"] and counts.equals(ref_counts), "每日有效截面数量与参照不一致"
    df.attrs["daily_counts"] = counts
    return df


def daily_rank_ic(df: pd.DataFrame) -> pd.Series:
    """日度截面 Rank IC：每日 pred 与 label 各自截面平均秩后求 Pearson 相关。"""
    r = df.groupby(level="datetime")[["pred", "label"]].rank()
    return r.groupby(level="datetime").apply(lambda g: g["pred"].corr(g["label"]))


def newey_west_t(series: pd.Series, lag: int = NW_LAG) -> dict:
    """Bartlett 核 Newey-West t（固定 lag，除以 T，无预白化、无自由度修正）。"""
    r = series.dropna().to_numpy(dtype=float)
    t_len = len(r)
    mean = r.mean()
    e = r - mean
    lrv = (e @ e) / t_len
    for j in range(1, lag + 1):
        w = 1.0 - j / (lag + 1.0)
        lrv += 2.0 * w * (e[j:] @ e[:-j]) / t_len
    se = float(np.sqrt(lrv / t_len))
    return {"mean": float(mean), "se": se, "t": float(mean / se), "T": t_len, "lag": lag, "kernel": "bartlett", "small_sample_correction": False}


def icir(series: pd.Series) -> float:
    """ICIR = 均值 / 标准差（ddof=1），不年化。"""
    s = series.dropna()
    return float(s.mean() / s.std(ddof=1))


def non_overlapping(series: pd.Series, h: int = H) -> dict:
    """NON_OVERLAPPING_RANK_IC_ROBUSTNESS_DIAGNOSTIC：21 个起点、步长 21 的非重叠抽样均值。"""
    s = series.sort_index()
    per_k = {}
    for k in range(h):
        sub = s.iloc[k::h]
        per_k[k] = {"mean": float(sub.mean()), "n_days": int(sub.notna().sum())}
    means = np.array([v["mean"] for v in per_k.values()])
    return {"label": "NON_OVERLAPPING_RANK_IC_ROBUSTNESS_DIAGNOSTIC", "mean_over_offsets": float(means.mean()),
            "min_over_offsets": float(means.min()), "max_over_offsets": float(means.max()), "per_offset": per_k}


def yearly(series: pd.Series) -> dict:
    """按自然年分组的日度 Rank IC 均值。"""
    return {int(y): float(v) for y, v in series.groupby(series.index.year).mean().items()}


def seed_metrics(df: pd.DataFrame) -> dict:
    """单个 seed 的全部预注册指标。"""
    ric = daily_rank_ic(df)
    nw = newey_west_t(ric)
    return {"rank_ic_mean": nw["mean"], "nw_t": nw["t"], "icir": icir(ric), "non_overlap": non_overlapping(ric),
            "yearly": yearly(ric), "n_days": int(ric.notna().sum())}


def model_summary(per_seed: dict) -> dict:
    """R03：各指标取 5 个 seed 的中位数；年度指标逐 seed 报告并给中位数。不挑选单个 seed。"""
    keys = sorted(per_seed)
    med = lambda f: float(np.median([f(per_seed[k]) for k in keys]))  # noqa: E731
    years = sorted({y for k in keys for y in per_seed[k]["yearly"]})
    return {
        "seeds": keys,
        "median_rank_ic_mean": med(lambda m: m["rank_ic_mean"]),
        "median_nw_t": med(lambda m: m["nw_t"]),
        "median_icir": med(lambda m: m["icir"]),
        "median_non_overlap_mean": med(lambda m: m["non_overlap"]["mean_over_offsets"]),
        "yearly_by_seed": {k: per_seed[k]["yearly"] for k in keys},
        "yearly_median": {y: float(np.median([per_seed[k]["yearly"][y] for k in keys])) for y in years},
    }


SEEDS = [0, 1, 2, 3, 4]  # 预注册种子；A_LightGBM 与 B_LSTM 必须各自恰好 5 个
C2_INTERPRETATION = "DIRECTIONAL_CONSISTENCY_DESCRIPTION_ONLY_NOT_A_PAIRED_STATISTICAL_TEST"


def ab_decision(a_per_seed: dict, b_per_seed: dict) -> dict:
    """
    预注册 B 优于 A 的三条件（必须同时满足）。
    c2 为五组同编号 seed 的方向一致性计数：相同整数 seed 不构成匹配实验对，只作描述，不计算配对检验。
    """
    assert sorted(a_per_seed) == SEEDS and sorted(b_per_seed) == SEEDS, "A/B 必须各含预注册的 5 个 seed"
    a_sum, b_sum = model_summary(a_per_seed), model_summary(b_per_seed)
    wins = sum(b_per_seed[s]["rank_ic_mean"] > a_per_seed[s]["rank_ic_mean"] for s in SEEDS)
    c1 = b_sum["median_rank_ic_mean"] > a_sum["median_rank_ic_mean"]
    c2 = wins >= 4
    c3 = b_sum["median_nw_t"] >= 2.0
    return {"same_index_seeds": SEEDS, "c1_median_rank_ic_B_gt_A": c1,
            "c2_same_index_B_gt_A_count": wins, "c2_pass": c2, "c2_interpretation": C2_INTERPRETATION,
            "c3_median_nw_t_B_ge_2": c3, "B_better_than_A": bool(c1 and c2 and c3)}


def full_report(a_per_seed: dict, b_per_seed: dict, ridge: dict) -> dict:
    """
    R03 完整结果报告：逐个列出 A_LightGBM 5 个 seed、B_LSTM 5 个 seed、A_Ridge 的全部指标
    （Rank IC 均值、ICIR、NW t、非重叠 Rank IC、各年度 Rank IC），并附 5 个 seed 中位数与 A/B 判定。
    缺任何一个 seed 或任何一项指标即报错，保证不会只输出中位数。
    """
    need = ("rank_ic_mean", "icir", "nw_t", "non_overlap", "yearly")

    def rows(per_seed: dict) -> dict:
        for k, m in per_seed.items():
            missing = [x for x in need if x not in m]
            assert not missing, f"seed {k} 缺指标 {missing}"
        return {k: {x: per_seed[k][x] for x in need} for k in sorted(per_seed)}

    # 先做完整性校验（缺指标给出明确断言），再计算中位数与判定
    a_rows, b_rows, ridge_row = rows(a_per_seed), rows(b_per_seed), rows({"ridge": ridge})["ridge"]
    rep = {
        "A_LightGBM": {"per_seed": a_rows, "median": model_summary(a_per_seed)},
        "B_LSTM": {"per_seed": b_rows, "median": model_summary(b_per_seed)},
        "A_Ridge_reference": ridge_row,
        "ab_decision": ab_decision(a_per_seed, b_per_seed),
        "ridge_in_main_conclusion": False,
    }
    assert len(rep["A_LightGBM"]["per_seed"]) == 5 and len(rep["B_LSTM"]["per_seed"]) == 5, "逐 seed 结果不完整"
    return rep
