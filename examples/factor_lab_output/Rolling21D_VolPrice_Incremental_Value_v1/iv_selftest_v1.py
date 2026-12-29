"""
Incremental Value 协议设计 —— 合成数据自检与方法论审查（不读取真实 OOS 预测，不计算真实指标）。

1. G1 实现正确性：闭式 ΔR² / 条件 RankIC 与 numpy lstsq 显式拟合逐日对照；恒等式 ΔR² = ρ_yl·r²(1−R²_base)；
   并列取平均秩。
2. 方法论审查：按 OOS 结构（939 日 × 每日 299 只 × 5 个 LSTM seed）在多种「LSTM 无增量信息」零假设与
   「有增量信息」备择下重复模拟，统计三种判定规则的通过率：
   - RULE_G2_AS_SPECIFIED：指令原文 G2（ΔR² 中位数均值 > 0、≥4 seed 均值 > 0、NW t 中位数 ≥ 2）；
   - RULE_CRIC_PCT：同构三条件，统计量换为条件 RankIC（IV-02 百分位秩）；
   - RULE_CRIC_NSCORE：同构三条件，统计量换为正态分数秩下的条件 RankIC（对照用）。
   合成数据：原始尺度 z（Ridge 分数）、u（Ridge 之外的信息）、ε 独立标准正态；
   y = b·z + γ·u + ε；Ridge = z；LSTM_seed = ρ·z + sqrt(1−ρ²)·(κ·u + sqrt(1−κ²)·v_seed)。
   γ = 0 即「LSTM 无增量信息」（给定 Ridge，y 与 LSTM 条件独立）。
输出 IV_SELFTEST.json。
运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Incremental_Value_v1/iv_selftest_v1.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

import iv_eval as iv  # noqa: E402  (同目录)

OUT = Path(__file__).resolve().parent
N_DAYS, N_INST, N_SEEDS = 939, 299, 5  # 与 OOS 结构一致：939 个信号日、每日中位 299 只、5 个 seed
REPS_NULL, REPS_ALT = 100, 40


def synth_panel(rng, n_days=30, n_inst=N_INST, b=0.25, gamma=0.06, rho=0.8):
    """G1 用小面板（含增量信息），走模块 iv.daily_iv 的完整 pandas 路径。"""
    days = pd.bdate_range("2023-01-03", periods=n_days)
    z, u, e = (rng.standard_normal((n_days, n_inst)) for _ in range(3))
    y = b * z + gamma * u + e
    l = rho * z + np.sqrt(1 - rho**2) * u
    idx = pd.MultiIndex.from_product([days, [f"S{i:03d}" for i in range(n_inst)]], names=["datetime", "instrument"])
    return pd.DataFrame({"y": y.ravel(), "r": z.ravel(), "l": l.ravel()}, index=idx)


def ranks(a):
    """逐行秩（连续变量无并列）→ (mid-rank 百分位, 正态分数) 两种变换。"""
    p = (a.argsort(axis=1).argsort(axis=1) + 0.5) / a.shape[1]
    return p, norm.ppf(p)


def corr(a, b):
    """逐行 Pearson 相关。"""
    a = a - a.mean(1, keepdims=True)
    b = b - b.mean(1, keepdims=True)
    return (a * b).sum(1) / np.sqrt((a * a).sum(1) * (b * b).sum(1))


def closed(y, r, l):
    """逐日闭式 ΔR² 与条件 RankIC（与 iv.daily_iv 同口径）。"""
    ryr, ryl, rrl = corr(y, r), corr(y, l), corr(r, l)
    r2b = ryr**2
    r2e = (ryr**2 + ryl**2 - 2 * ryr * ryl * rrl) / (1 - rrl**2)
    pcor = (ryl - ryr * rrl) / np.sqrt((1 - ryr**2) * (1 - rrl**2))
    return r2e - r2b, pcor, ryr, rrl


def nw_t(x):
    """调用冻结 protocol_eval 的 Newey-West（Bartlett、lag 20）。"""
    return iv.pe.newey_west_t(pd.Series(x))["t"]


def three_cond(means, ts):
    """同构三条件：5 seed 均值中位数 > 0、≥4 个 seed 均值 > 0、NW t 中位数 ≥ 2。"""
    return bool(np.median(means) > 0 and sum(m > 0 for m in means) >= 4 and np.median(ts) >= 2)


def scenario(rng, b, gamma, rho, kappa, reps):
    """单一参数场景的重复模拟，返回三种规则通过率与统计量均值。"""
    pass_g2 = pass_cp = pass_cn = 0
    acc = {"delta_r2": [], "cric_pct": [], "cric_nscore": [], "ridge_rank_ic": [], "rho_ridge_lstm": []}
    for _ in range(reps):
        z, u, e = (rng.standard_normal((N_DAYS, N_INST)) for _ in range(3))
        y = b * z + gamma * u + e
        (yp, yn), (zp, zn) = ranks(y), ranks(z)
        dm, dt, cpm, cpt, cnm, cnt = [], [], [], [], [], []
        for _s in range(N_SEEDS):
            v = rng.standard_normal((N_DAYS, N_INST))
            l = rho * z + np.sqrt(1 - rho**2) * (kappa * u + np.sqrt(1 - kappa**2) * v)
            lp, ln = ranks(l)
            d, cp, ryr, rrl = closed(yp, zp, lp)
            _, cn, _, _ = closed(yn, zn, ln)
            dm.append(d.mean()); dt.append(nw_t(d))
            cpm.append(cp.mean()); cpt.append(nw_t(cp))
            cnm.append(cn.mean()); cnt.append(nw_t(cn))
            acc["delta_r2"].append(d.mean()); acc["cric_pct"].append(cp.mean()); acc["cric_nscore"].append(cn.mean())
            acc["ridge_rank_ic"].append(ryr.mean()); acc["rho_ridge_lstm"].append(rrl.mean())
        pass_g2 += three_cond(dm, dt)
        pass_cp += three_cond(cpm, cpt)
        pass_cn += three_cond(cnm, cnt)
    return {"params": {"b": b, "gamma": gamma, "rho": rho, "kappa": kappa, "reps": reps},
            "RULE_G2_AS_SPECIFIED_pass_rate": pass_g2 / reps,
            "RULE_CRIC_PCT_pass_rate": pass_cp / reps,
            "RULE_CRIC_NSCORE_pass_rate": pass_cn / reps,
            "avg_seed_mean": {k: round(float(np.mean(v)), 5) for k, v in acc.items()},
            "theory_null_expected_delta_r2": round(1 / (N_INST - 2), 5)}


def main() -> None:
    t0 = time.time()
    rng = np.random.default_rng(20261221)
    res: dict = {"structure": {"n_days": N_DAYS, "n_inst_per_day": N_INST, "n_seeds": N_SEEDS,
                               "nw": "frozen protocol_eval.newey_west_t (Bartlett, lag 20)"}}

    # 1. G1：模块实现 vs lstsq；恒等式；快速向量化路径与模块一致
    panel = synth_panel(rng)
    daily = iv.daily_iv(panel)
    diffs = []
    for day in daily.index[:10]:
        chk = iv.lstsq_check(panel, day)
        diffs.append(max(abs(chk[k] - daily.loc[day, k]) for k in ("r2_base", "r2_ext", "delta_r2", "cond_rank_ic")))
    ident = float((daily["delta_r2"] - daily["cond_rank_ic"] ** 2 * (1 - daily["r2_base"])).abs().max())
    arr = {k: panel[k].to_numpy().reshape(30, N_INST) for k in ("y", "r", "l")}
    fd, fc, _, _ = closed(ranks(arr["y"])[0], ranks(arr["r"])[0], ranks(arr["l"])[0])
    fast_diff = float(max(np.abs(fd - daily["delta_r2"].to_numpy()).max(), np.abs(fc - daily["cond_rank_ic"].to_numpy()).max()))
    tie_ok = bool(np.allclose(iv.midrank_pct(pd.Series([1.0, 1.0, 2.0])).to_numpy(), [1 / 3, 1 / 3, 2.5 / 3]))
    res["G1"] = {"closed_form_vs_lstsq_max_abs_diff": float(max(diffs)),
                 "identity_max_abs_diff": ident, "fast_vs_module_max_abs_diff": fast_diff,
                 "tie_average_rank_ok": tie_ok, "delta_r2_min_over_days": float(daily["delta_r2"].min()),
                 "pass": bool(max(diffs) < 1e-10 and ident < 1e-12 and fast_diff < 1e-10 and tie_ok)}

    # 2. 方法论审查场景（b=0.05 使 Ridge 日度 RankIC ≈ 0.05，接近 Alpha 阶段量级；b=0.25 为压力场景）
    grid = {
        "NULL_0_y_pure_noise": dict(b=0.0, gamma=0.0, rho=0.6, kappa=0.0, reps=REPS_NULL),
        "NULL_1_realistic_rho0.3": dict(b=0.05, gamma=0.0, rho=0.3, kappa=0.0, reps=REPS_NULL),
        "NULL_1_realistic_rho0.6": dict(b=0.05, gamma=0.0, rho=0.6, kappa=0.0, reps=REPS_NULL),
        "NULL_1_realistic_rho0.9": dict(b=0.05, gamma=0.0, rho=0.9, kappa=0.0, reps=REPS_NULL),
        "NULL_2_stress_b0.25_rho0.6": dict(b=0.25, gamma=0.0, rho=0.6, kappa=0.0, reps=REPS_NULL),
        "NULL_3_lstm_sees_u_but_y_not": dict(b=0.05, gamma=0.0, rho=0.6, kappa=0.7, reps=REPS_NULL),
        "ALT_weak_gamma0.02": dict(b=0.05, gamma=0.02, rho=0.6, kappa=0.7, reps=REPS_ALT),
        "ALT_moderate_gamma0.04": dict(b=0.05, gamma=0.04, rho=0.6, kappa=0.7, reps=REPS_ALT),
    }
    res["scenarios"] = {}
    for name, kw in grid.items():
        res["scenarios"][name] = scenario(rng, **kw)
        print(name, json.dumps({k: v for k, v in res["scenarios"][name].items() if k.endswith("rate")}), flush=True)

    nulls = {k: v for k, v in res["scenarios"].items() if k.startswith("NULL")}
    res["summary"] = {
        "RULE_G2_AS_SPECIFIED_max_null_pass_rate": max(v["RULE_G2_AS_SPECIFIED_pass_rate"] for v in nulls.values()),
        "RULE_G2_AS_SPECIFIED_min_null_pass_rate": min(v["RULE_G2_AS_SPECIFIED_pass_rate"] for v in nulls.values()),
        "RULE_CRIC_PCT_null_pass_rates": {k: v["RULE_CRIC_PCT_pass_rate"] for k, v in nulls.items()},
        "RULE_CRIC_NSCORE_null_pass_rates": {k: v["RULE_CRIC_NSCORE_pass_rate"] for k, v in nulls.items()},
        "facts": [
            "ΔR² 为嵌套 OLS 样本内拟合增量，逐日恒 ≥ 0；零假设下均值 ≈ 1/(n−2)，日度波动小，NW t 远大于 2。",
            "RULE_G2_AS_SPECIFIED 以 ΔR²>0 与 ΔR² 的 NW t≥2 判定，在全部零假设场景下判为支持增量信息。",
            "条件 RankIC 有符号；在 y 纯噪声零假设下均值约 0。在原始尺度线性、秩尺度非线性的条件独立零假设下，"
            "对 Ridge 百分位秩做线性条件化不能完全剔除 Ridge 信息，存在随 Ridge 预测力增大的正偏；见各场景通过率。",
        ],
    }
    res["all_implementation_checks_pass"] = res["G1"]["pass"]
    res["runtime_sec"] = round(time.time() - t0, 1)
    (OUT / "IV_SELFTEST.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res["G1"], ensure_ascii=False), json.dumps(res["summary"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
