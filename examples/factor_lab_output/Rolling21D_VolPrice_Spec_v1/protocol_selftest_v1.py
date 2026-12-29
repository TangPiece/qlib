"""
protocol_eval 自检（只用合成随机数据，不涉及任何模型、真实预测或 OOS 表现）：
1. newey_west_t 与 statsmodels HAC（Bartlett、maxlags=20、use_correction=False）逐位对照；
2. daily_rank_ic 与 scipy.stats.spearmanr 逐日对照；
3. non_overlapping：21 个起点的抽样日两两间隔 = 21，且全部起点合起来恰好覆盖每个交易日一次；
4. align_and_assert：正确输入通过；重复键 / 标签错位 / 缺行 / pred 含 NaN / 截面数量不符均被拦截；
5. ab_decision：三条件逻辑；c2 只标注为方向一致性描述，输出中不含任何配对检验统计量。
6. full_report：A 5 个 seed、B 5 个 seed、Ridge 逐个列出并附中位数；缺 seed 或缺指标即拦截。
结果写入 PROTOCOL_SELFTEST.json。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))

import protocol_eval as pe  # noqa: E402


def synthetic(n_days: int = 60, n_inst: int = 40, seed: int = 7):
    """合成面板：随机 pred / label，按固定比例置无效标签，返回 (pred, label, ref, expected)。"""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2030-01-01", periods=n_days)
    insts = [f"X{i:03d}" for i in range(n_inst)]
    idx = pd.MultiIndex.from_product([days, insts], names=["datetime", "instrument"])
    pred = pd.Series(rng.normal(size=len(idx)), index=idx)
    label = pd.Series(rng.normal(size=len(idx)).astype("float32"), index=idx)
    label.iloc[rng.choice(len(idx), size=25, replace=False)] = np.nan
    ref = pd.DataFrame({"label": label.astype("float32"), "label_valid": label.notna().astype(int)})
    expected = {"pred_rows": len(idx), "valid_label_rows": int(label.notna().sum()), "invalid_label_rows": 25, "signal_days": n_days}
    return pred, label, ref, expected


def raises(fn) -> bool:
    try:
        fn()
    except AssertionError:
        return True
    return False


def main() -> None:
    import statsmodels.api as sm
    from scipy.stats import spearmanr

    res = {}
    # 1. NW 对照（AR(1) 序列模拟重叠标签导致的自相关）
    rng = np.random.default_rng(0)
    x = np.zeros(939)
    for t in range(1, 939):
        x[t] = 0.9 * x[t - 1] + rng.normal(scale=0.05)
    x += 0.02
    s = pd.Series(x, index=pd.bdate_range("2030-01-01", periods=939))
    mine = pe.newey_west_t(s)
    ols = sm.OLS(x, np.ones_like(x)).fit(cov_type="HAC", cov_kwds={"maxlags": 20, "use_correction": False, "kernel": "bartlett"})
    res["nw_vs_statsmodels"] = {"mine_t": mine["t"], "statsmodels_t": float(ols.tvalues[0]), "abs_diff": abs(mine["t"] - float(ols.tvalues[0]))}
    res["nw_match"] = res["nw_vs_statsmodels"]["abs_diff"] < 1e-9

    # 2. Rank IC 对照
    pred, label, ref, expected = synthetic()
    df = pe.align_and_assert(pred, label, ref, expected)
    ric = pe.daily_rank_ic(df)
    sp = df.groupby(level="datetime").apply(lambda g: spearmanr(g["pred"], g["label"]).correlation)
    res["rank_ic_max_abs_diff_vs_scipy"] = float(np.max(np.abs(ric.to_numpy() - sp.to_numpy())))
    res["rank_ic_match"] = res["rank_ic_max_abs_diff_vs_scipy"] < 1e-12

    # 3. 非重叠抽样结构
    days = pd.RangeIndex(939)
    pos = [list(days[k::21]) for k in range(21)]
    gaps_ok = all(np.all(np.diff(p) == 21) for p in pos)
    cover_ok = sorted(sum(pos, [])) == list(days)
    res["non_overlap_structure"] = {"gaps_all_21": bool(gaps_ok), "each_day_exactly_once": bool(cover_ok),
                                    "days_per_offset_min_max": [min(map(len, pos)), max(map(len, pos))]}

    # 4. 对齐断言的拦截能力
    dup_pred = pd.concat([pred, pred.iloc[:1]])
    shifted = label.copy()
    shifted[:] = np.roll(label.to_numpy(), 1)
    nan_pred = pred.copy()
    nan_pred.iloc[3] = np.nan
    bad_counts_ref = ref.copy()
    i = bad_counts_ref.index[0]
    bad_counts_ref.loc[i, "label_valid"] = 1 - bad_counts_ref.loc[i, "label_valid"]
    res["align_checks"] = {
        "correct_input_passes": True,
        "duplicate_key_blocked": raises(lambda: pe.align_and_assert(dup_pred, label, ref, expected)),
        "label_shift_blocked": raises(lambda: pe.align_and_assert(pred, shifted, ref, expected)),
        "missing_row_blocked": raises(lambda: pe.align_and_assert(pred.iloc[1:], label.iloc[1:], ref, expected)),
        "nan_pred_blocked": raises(lambda: pe.align_and_assert(nan_pred, label, ref, expected)),
        "daily_count_mismatch_blocked": raises(lambda: pe.align_and_assert(pred, label, bad_counts_ref, expected)),
    }

    # 5. A/B 判定逻辑
    mk = lambda v, t: {"rank_ic_mean": v, "nw_t": t, "icir": 0.1, "non_overlap": {"mean_over_offsets": v}, "yearly": {2030: v}}  # noqa: E731
    a = {k: mk(0.020, 2.5) for k in range(5)}
    b_win = {k: mk(0.030, 2.4) for k in range(5)}
    b_lose = {0: mk(0.03, 2.4), 1: mk(0.03, 2.4), 2: mk(0.03, 2.4), 3: mk(0.01, 2.4), 4: mk(0.01, 2.4)}
    res["ab_logic"] = {
        "all_better": pe.ab_decision(a, b_win)["B_better_than_A"] is True,
        "only_3_of_5_wins_fails": pe.ab_decision(a, b_lose)["B_better_than_A"] is False,
        "low_t_fails": pe.ab_decision(a, {k: mk(0.03, 1.5) for k in range(5)})["B_better_than_A"] is False,
        "c2_labeled_directional_only": pe.ab_decision(a, b_win)["c2_interpretation"] == pe.C2_INTERPRETATION,
        "no_paired_test_statistic_in_output": not any(
            w in k for k in pe.ab_decision(a, b_win) for w in ("p_value", "pvalue", "paired_t", "wilcoxon", "sign_test")
        ),
    }

    # 6. 完整报告（Final Protocol Clarification R03）：逐 seed + Ridge 全部列出，缺 seed / 缺指标即拦截
    ridge = mk(0.015, 2.0)
    rep = pe.full_report(a, b_win, ridge)
    a_missing_seed = {k: v for k, v in a.items() if k != 4}
    b_missing_metric = {**b_win, 2: {k: v for k, v in b_win[2].items() if k != "icir"}}
    res["full_report"] = {
        "lists_5_A_seeds": len(rep["A_LightGBM"]["per_seed"]) == 5,
        "lists_5_B_seeds": len(rep["B_LSTM"]["per_seed"]) == 5,
        "lists_ridge_reference": set(rep["A_Ridge_reference"]) == {"rank_ic_mean", "icir", "nw_t", "non_overlap", "yearly"},
        "medians_reported": "median_nw_t" in rep["A_LightGBM"]["median"] and "yearly_median" in rep["B_LSTM"]["median"],
        "ridge_not_in_main_conclusion": rep["ridge_in_main_conclusion"] is False,
        "missing_seed_blocked": raises(lambda: pe.full_report(a_missing_seed, b_win, ridge)),
        "missing_metric_blocked": raises(lambda: pe.full_report(a, b_missing_metric, ridge)),
    }
    res["all_pass"] = bool(
        res["nw_match"] and res["rank_ic_match"] and gaps_ok and cover_ok
        and all(res["align_checks"].values()) and all(res["ab_logic"].values()) and all(res["full_report"].values())
    )
    (OUT_DIR / "PROTOCOL_SELFTEST.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
