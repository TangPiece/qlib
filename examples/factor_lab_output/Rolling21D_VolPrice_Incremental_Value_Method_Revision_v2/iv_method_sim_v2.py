"""
Incremental Value Method Revision v2 —— 合成数据方法验证（不读取任何真实预测 / 标签数值）。

内容：
1. 实现校验：快速秩 = 平均秩（无并列）；并列平均秩；三次 / 线性样本内残差相关与 lstsq 显式拟合一致；
   1 次多项式样本内 = 闭式偏相关；交叉拟合与逐折 lstsq 显式循环一致。
2. 场景模拟（每场景 REPS 次，结构同 OOS：939 日 × 每日 294–300 只 × 5 个 LSTM seed）：
   合成机制（v1 保留并扩展）：
     y_t = b · q_y(z_t) + γ_t · u_t + ε_t；Ridge = z；
     LSTM_s = ρ_s · q_l(z) + sqrt(1−ρ_s²) · (κ_s · u + sqrt(1−κ_s²) · v_s)
   γ ≡ 0 为零假设（给定 Ridge 分数 z，y 与 LSTM 条件独立）。
   q：linear = z；quad = (z + 0.5(z²−1))/√1.5；relu = (max(z,0) − 1/√(2π)) / √(0.5 − 1/(2π))。
   选项：ts（z/u/v AR(1) φ=0.9；ε 为 21 日重叠 MA(20)，模拟重叠标签）；n_var（每日 n ∈ [294, 300] 均匀）；
   hetero（股票噪声尺度 lognormal(0, 0.5) + 10 组组内共同冲击，方差 0.3）；seed_het（各 seed ρ_s、κ_s 随机）。
3. 判定规则（运行前固定，阈值不搜索）：
   AGG_MED ：5 seed 均值中位数 > 0、≥4 seed 均值 > 0、5 seed NW t 中位数 ≥ 2（v1 G2 结构）
   AGG_ENS ：5 seed 日度统计量逐日平均成一条序列，其 NW t ≥ 2，且 ≥4 seed 均值 > 0
   AGG_ALL5：5 个 seed 的 NW t 均 ≥ 2
   NW 一律用 Alpha 冻结 protocol_eval.newey_west_t（Bartlett、lag 20、除以 T、无修正、无预白化）。
4. 候选资格（运行前固定）：某「方法 × 汇总规则」在每一个零假设场景的经验误判率点估计 ≤ 0.05，才列为 G2 候选；
   同时报告 Clopper-Pearson 95% 区间。
输出 IV_METHOD_SIM_V2.json。
运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Incremental_Value_Method_Revision_v2/iv_method_sim_v2.py
"""

from __future__ import annotations

import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import beta as beta_dist
from scipy.stats import kurtosis, skew

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT))
sys.path.insert(0, str(OUT.parent / "Rolling21D_VolPrice_Spec_v1"))
import iv_methods_v2 as m  # noqa: E402
import protocol_eval as pe  # noqa: E402  冻结 NW，只读调用

N_DAYS, N_MAX, N_SEEDS, N_FIXED = 939, 300, 5, 299
YEAR_BOUNDS = [0, 252, 504, 756, N_DAYS]  # 合成「年度」：前三年各 252 日，第四年 183 日（对应 2026 非完整年）
REPS_NULL, REPS_ALT = 200, 100
RULES = ["AGG_MED", "AGG_ENS", "AGG_ALL5"]
ACF_LAGS = [1, 5, 10, 20, 21, 30]
QUALIFY_MAX_NULL_FPR = 0.05


# ---------- 合成数据 ----------

def q_fn(z, kind):
    """Ridge 分数到 y / LSTM 的映射（标准化到均值 0、方差 1）。"""
    if kind == "linear":
        return z
    if kind == "quad":
        return (z + 0.5 * (z**2 - 1)) / np.sqrt(1.5)
    if kind == "relu":
        return (np.maximum(z, 0) - 1 / np.sqrt(2 * np.pi)) / np.sqrt(0.5 - 1 / (2 * np.pi))
    raise ValueError(kind)


def ar1(rng, phi, shape):
    """沿时间轴（axis 0）的平稳 AR(1)，边际方差 1。"""
    e = rng.standard_normal(shape)
    out = np.empty(shape)
    out[0] = e[0]
    s = np.sqrt(1 - phi**2)
    for t in range(1, shape[0]):
        out[t] = phi * out[t - 1] + s * e[t]
    return out


def ma_overlap(rng, shape, h=21):
    """21 日重叠和（MA(20)），方差 1，模拟重叠 21 日收益标签的日度自相关。"""
    e = rng.standard_normal((shape[0] + h - 1, shape[1]))
    c = np.cumsum(e, axis=0)
    c = np.vstack([np.zeros((1, shape[1])), c])
    return (c[h:] - c[:-h]) / np.sqrt(h)


def base_noise(rng, ts, shape):
    """z / u / v 类信号：ts 时 AR(1) φ=0.9，否则独立同分布。"""
    return ar1(rng, 0.9, shape) if ts else rng.standard_normal(shape)


def gen_rep(rng, p):
    """生成一次重复：返回 y、z (D, N_MAX)，各 seed LSTM 列表，每日 n_t。"""
    shape = (N_DAYS, N_MAX)
    z = base_noise(rng, p["ts"], shape)
    u = base_noise(rng, p["ts"], shape)
    eps = ma_overlap(rng, shape) if p["ts"] else rng.standard_normal(shape)
    if p["hetero"]:
        sig = np.exp(rng.normal(0, 0.5, N_MAX))
        sig /= np.sqrt((sig**2).mean())
        grp = np.arange(N_MAX) % 10
        g = ma_overlap(rng, (N_DAYS, 10)) if p["ts"] else rng.standard_normal((N_DAYS, 10))
        eps = (eps * sig + np.sqrt(0.3) * g[:, grp]) / np.sqrt(1.3)
    gam = p["gamma"]
    if isinstance(gam, list):  # 按「年度」变化的增量强度
        gt = np.zeros(N_DAYS)
        for k in range(4):
            gt[YEAR_BOUNDS[k]:YEAR_BOUNDS[k + 1]] = gam[k]
        gam = gt[:, None]
    y = p["b"] * q_fn(z, p["y_nl"]) + gam * u + eps
    lstms = []
    for _s in range(N_SEEDS):
        if p["seed_het"]:
            rho = float(np.clip(p["rho"] + rng.uniform(-0.2, 0.1), 0.1, 0.97))
            kap = float(rng.uniform(0.3, 0.9))
        else:
            rho, kap = p["rho"], p["kappa"]
        v = base_noise(rng, p["ts"], shape)
        lstms.append(rho * q_fn(z, p["l_nl"]) + np.sqrt(1 - rho**2) * (kap * u + np.sqrt(1 - kap**2) * v))
    n_t = rng.integers(294, 301, N_DAYS) if p["n_var"] else np.full(N_DAYS, N_FIXED)
    return y, z, lstms, n_t


def daily_stats(y, z, lstms, n_t):
    """按每日 n_t 分块（取前 n_t 列，列序 = instrument 代码序），返回 {seed: {method: (D,)}}。"""
    out = {s: {k: np.empty(N_DAYS) for k in m.METHODS} for s in range(N_SEEDS)}
    for n in np.unique(n_t):
        idx = np.where(n_t == n)[0]
        yp = m.pct_rank(y[idx, :n], True)
        rp = m.pct_rank(z[idx, :n], True)
        yn, rn = m.normal_score(yp), m.normal_score(rp)
        for s, l in enumerate(lstms):
            lp = m.pct_rank(l[idx, :n], True)
            res = m.all_methods(yp, rp, lp, yn, rn, m.normal_score(lp))
            for k, v in res.items():
                out[s][k][idx] = v
    return out


# ---------- 统计与判定 ----------

def nw_t(x):
    """冻结 NW t。"""
    return pe.newey_west_t(pd.Series(x))["t"]


def acf(x, lags):
    """样本自相关。"""
    e = x - x.mean()
    d = e @ e
    return [float(e[k:] @ e[:-k] / d) for k in lags]


def rep_eval(stats):
    """单次重复：每个方法的 seed 均值、seed t、集成 t、三种规则判定、seed0 日度序列形态。"""
    out = {}
    for k in m.METHODS:
        series = [stats[s][k] for s in range(N_SEEDS)]
        means = np.array([x.mean() for x in series])
        ts = np.array([nw_t(x) for x in series])
        ens = np.mean(series, axis=0)
        ens_t = nw_t(ens)
        npos = int((means > 0).sum())
        out[k] = {
            "means": means, "ts": ts, "ens_t": ens_t, "npos": npos,
            "AGG_MED": bool(np.median(means) > 0 and npos >= 4 and np.median(ts) >= 2),
            "AGG_ENS": bool(ens_t >= 2 and npos >= 4),
            "AGG_ALL5": bool((ts >= 2).all()),
            "acf": acf(series[0], ACF_LAGS), "skew": float(skew(series[0])), "kurt": float(kurtosis(series[0])),
            "yearly_ens": [float(ens[YEAR_BOUNDS[j]:YEAR_BOUNDS[j + 1]].mean()) for j in range(4)],
        }
    return out


def cp_interval(k, n):
    """Clopper-Pearson 95% 区间。"""
    lo = 0.0 if k == 0 else float(beta_dist.ppf(0.025, k, n - k + 1))
    hi = 1.0 if k == n else float(beta_dist.ppf(0.975, k + 1, n - k))
    return [round(lo, 4), round(hi, 4)]


def tsum(v):
    """t 值经验分布摘要。"""
    v = np.asarray(v)
    return {"mean": round(float(v.mean()), 3), "sd": round(float(v.std(ddof=1)), 3),
            "q05": round(float(np.quantile(v, 0.05)), 3), "q50": round(float(np.quantile(v, 0.5)), 3),
            "q95": round(float(np.quantile(v, 0.95)), 3), "share_ge_2": round(float((v >= 2).mean()), 4),
            "share_abs_ge_1.96": round(float((np.abs(v) >= 1.96).mean()), 4)}


def run_scenario(args):
    """单场景全部重复（子进程）；返回场景汇总。"""
    name, p, reps, seed = args
    rng = np.random.default_rng(seed)
    t0 = time.time()
    recs = []
    for _ in range(reps):
        recs.append(rep_eval(daily_stats(*gen_rep(rng, p))))
    summ = {}
    for k in m.METHODS:
        rs = [r[k] for r in recs]
        rates = {}
        for rule in RULES:
            c = sum(r[rule] for r in rs)
            rates[rule] = {"pass_rate": c / reps, "cp95": cp_interval(c, reps)}
        summ[k] = {
            "rules": rates,
            "mean_stat": float(np.mean([r["means"].mean() for r in rs])),
            "sd_seed_mean_over_reps": float(np.std([r["means"][0] for r in rs], ddof=1)),
            "seed_t_distribution": tsum(np.concatenate([r["ts"] for r in rs])),
            "ensemble_t_distribution": tsum([r["ens_t"] for r in rs]),
            "n_positive_seed_hist": np.bincount([r["npos"] for r in rs], minlength=6).tolist(),
            "acf_seed0_avg": dict(zip(map(str, ACF_LAGS), np.round(np.mean([r["acf"] for r in rs], axis=0), 3).tolist())),
            "skew_seed0_avg": round(float(np.mean([r["skew"] for r in rs])), 3),
            "excess_kurt_seed0_avg": round(float(np.mean([r["kurt"] for r in rs])), 3),
            "yearly_ensemble_mean_avg": np.round(np.mean([r["yearly_ens"] for r in rs], axis=0), 5).tolist(),
        }
    return name, {"params": p, "reps": reps, "rng_seed": seed, "runtime_sec": round(time.time() - t0, 1), "methods": summ}


# ---------- 场景（运行前固定；全部报告，不剔除不利场景） ----------

def P(**kw):
    """场景参数，默认：线性、ρ=0.6、κ=0、γ=0、无 ts / n_var / hetero / seed_het。"""
    base = dict(b=0.05, y_nl="linear", l_nl="linear", rho=0.6, kappa=0.0, gamma=0.0,
                ts=False, n_var=False, hetero=False, seed_het=False)
    base.update(kw)
    return base


REAL = dict(ts=True, n_var=True, hetero=True, seed_het=True)
SCENARIOS = {
    "N01_pure_noise_y": (P(b=0.0), REPS_NULL),
    "N02_ridge_weak": (P(b=0.05), REPS_NULL),
    "N03_ridge_strong": (P(b=0.25), REPS_NULL),
    "N04_lstm_ridge_high_corr_rho0.95": (P(b=0.05, rho=0.95), REPS_NULL),
    "N05_lstm_y_unrelated_info_kappa0.7": (P(b=0.05, kappa=0.7), REPS_NULL),
    "N06a_nonlinear_quad_weak": (P(b=0.10, y_nl="quad", l_nl="quad"), REPS_NULL),
    "N06b_nonlinear_quad_strong": (P(b=0.25, y_nl="quad", l_nl="quad"), REPS_NULL),
    "N06c_nonlinear_relu": (P(b=0.15, y_nl="relu", l_nl="relu"), REPS_NULL),
    "N06d_nonlinear_y_only_quad": (P(b=0.15, y_nl="quad", l_nl="linear"), REPS_NULL),
    "N07_seed_heterogeneity": (P(b=0.05, seed_het=True), REPS_NULL),
    "N08_time_series_dependence": (P(b=0.05, ts=True), REPS_NULL),
    "N09_varying_cross_section_size": (P(b=0.05, n_var=True), REPS_NULL),
    "N10_cross_sectional_heterogeneity": (P(b=0.05, hetero=True), REPS_NULL),
    "N11_composite_realistic": (P(b=0.05, **REAL), REPS_NULL),
    "N12_composite_nonlinear_strong": (P(b=0.25, y_nl="quad", l_nl="quad", **REAL), REPS_NULL),
    "A01_weak_gamma0.02": (P(b=0.05, gamma=0.02, **REAL), REPS_ALT),
    "A02_moderate_gamma0.04": (P(b=0.05, gamma=0.04, **REAL), REPS_ALT),
    "A03_strong_gamma0.08": (P(b=0.05, gamma=0.08, **REAL), REPS_ALT),
    "A04_yearly_varying_0.06_0.06_0_0": (P(b=0.05, gamma=[0.06, 0.06, 0.0, 0.0], **REAL), REPS_ALT),
}


# ---------- 实现校验 ----------

def impl_checks(rng):
    """实现正确性：与显式 lstsq / rankdata 对照。"""
    d, n = 6, 299
    y, r, l = (rng.standard_normal((d, n)) for _ in range(3))
    l = 0.6 * r + 0.8 * l
    y = 0.2 * r + 0.1 * l + y
    yp, rp, lp = (m.pct_rank(a, True) for a in (y, r, l))
    out = {"fast_rank_eq_average_rank": bool(np.allclose(yp, m.pct_rank(y, False)))}
    out["tie_average_rank"] = bool(np.allclose(m.pct_rank(np.array([[1.0, 1.0, 2.0]])), [[1 / 3, 1 / 3, 2.5 / 3]]))
    yn, rn, ln = (m.normal_score(a) for a in (yp, rp, lp))
    out["deg1_insample_eq_closed_form_maxdiff"] = float(np.abs(m.partial_corr_insample(yn, rn, ln, 1) - m.partial_corr_lin(yn, rn, ln)).max())
    # 显式 lstsq：三次样本内 + 交叉拟合（逐日、逐折循环）
    ins, cf = [], []
    for t in range(d):
        x = np.column_stack([rn[t] ** k for k in range(4)])
        ry = yn[t] - x @ np.linalg.lstsq(x, yn[t], rcond=None)[0]
        rl = ln[t] - x @ np.linalg.lstsq(x, ln[t], rcond=None)[0]
        ins.append(np.corrcoef(ry, rl)[0, 1])
        fold = np.arange(n) % 5
        ey, el = np.empty(n), np.empty(n)
        for k in range(5):
            te, tr = fold == k, fold != k
            ey[te] = yn[t, te] - x[te] @ np.linalg.lstsq(x[tr], yn[t, tr], rcond=None)[0]
            el[te] = ln[t, te] - x[te] @ np.linalg.lstsq(x[tr], ln[t, tr], rcond=None)[0]
        cf.append(np.corrcoef(ey, el)[0, 1])
    out["cubic_insample_vs_lstsq_maxdiff"] = float(np.abs(np.array(ins) - m.partial_corr_insample(yn, rn, ln, 3)).max())
    out["cubic_crossfit_vs_lstsq_maxdiff"] = float(np.abs(np.array(cf) - m.partial_corr_crossfit(yn, rn, ln, 3)).max())
    out["fold_sizes_n294_to_300"] = {int(k): np.bincount(np.arange(k) % 5).tolist() for k in range(294, 301)}
    out["normal_score_max_abs_n300"] = float(m.normal_score(np.array([[1 - 0.5 / 300]]))[0, 0])
    out["pass"] = bool(out["fast_rank_eq_average_rank"] and out["tie_average_rank"]
                       and out["deg1_insample_eq_closed_form_maxdiff"] < 1e-10
                       and out["cubic_insample_vs_lstsq_maxdiff"] < 1e-8 and out["cubic_crossfit_vs_lstsq_maxdiff"] < 1e-8)
    return out


def main() -> None:
    t0 = time.time()
    res = {"structure": {"n_days": N_DAYS, "n_per_day": "299 fixed or U[294,300]", "n_seeds": N_SEEDS,
                         "reps_null": REPS_NULL, "reps_alt": REPS_ALT, "rules": RULES,
                         "qualify_rule": f"every null scenario point FPR <= {QUALIFY_MAX_NULL_FPR}",
                         "nw": "frozen protocol_eval.newey_west_t (Bartlett, lag 20, /T, no correction, no prewhitening)"}}
    res["implementation_checks"] = impl_checks(np.random.default_rng(1))
    print("impl", json.dumps(res["implementation_checks"]["pass"]), flush=True)
    assert res["implementation_checks"]["pass"], res["implementation_checks"]
    jobs = [(name, p, reps, 20261221 + i) for i, (name, (p, reps)) in enumerate(SCENARIOS.items())]
    res["scenarios"] = {}
    with Pool(9) as pool:
        for name, r in pool.imap_unordered(run_scenario, jobs):
            res["scenarios"][name] = r
            print(name, r["runtime_sec"], {k: r["methods"][k]["rules"]["AGG_ENS"]["pass_rate"] for k in m.METHODS}, flush=True)
    res["scenarios"] = {k: res["scenarios"][k] for k in SCENARIOS}

    # 汇总：方法 × 规则 的最大零假设误判率 / 最小备择功效
    nulls = [k for k in SCENARIOS if k.startswith("N")]
    alts = [k for k in SCENARIOS if k.startswith("A")]
    table = {}
    for meth in m.METHODS:
        for rule in RULES:
            fpr = {s: res["scenarios"][s]["methods"][meth]["rules"][rule]["pass_rate"] for s in nulls}
            pw = {s: res["scenarios"][s]["methods"][meth]["rules"][rule]["pass_rate"] for s in alts}
            worst = max(fpr, key=fpr.get)
            table[f"{meth}|{rule}"] = {"max_null_fpr": fpr[worst], "worst_null_scenario": worst,
                                       "max_null_fpr_cp95": res["scenarios"][worst]["methods"][meth]["rules"][rule]["cp95"],
                                       "mean_null_fpr": round(float(np.mean(list(fpr.values()))), 4),
                                       "power": pw, "min_power": min(pw.values()),
                                       "qualified": fpr[worst] <= QUALIFY_MAX_NULL_FPR}
    res["method_rule_table"] = table
    res["qualified_candidates"] = sorted([k for k, v in table.items() if v["qualified"]],
                                         key=lambda k: -table[k]["min_power"])
    res["runtime_sec"] = round(time.time() - t0, 1)
    (OUT / "IV_METHOD_SIM_V2.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: {kk: table[k][kk] for kk in ("max_null_fpr", "worst_null_scenario", "min_power")} for k in table},
                     ensure_ascii=False, indent=1))
    print("qualified", res["qualified_candidates"], "runtime", res["runtime_sec"])


if __name__ == "__main__":
    main()
