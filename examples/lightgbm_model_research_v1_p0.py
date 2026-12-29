#!/usr/bin/env python3
"""LightGBM_Model_Research_v1 —— P0 Freeze Audit（数据 / 标签 / 切分 / Qlib 接口审计）。

职责：
  - 只做冻结前审计：LGBModel 超参接口、CSI300 PIT、Alpha158 覆盖、复权一致性、
    H10/H21/H42 超额标签（Qlib 表达式 vs 直接读 bin 手算对账）、按退出日 purge 的切分 manifest、
    COST_V1 账本与 ALSTM / MOM12-1 对照可用性、EP Forward 指纹前后核对。
  - 不训练任何模型、不生成预测、不跑交易回测、不搜参（P1–P3 另行授权）。
  - 产物只写 qlib/examples/factor_lab_output/LightGBM_Model_Research_v1/。
Paper=NO，Live=NO；EP Forward 只读。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml

# --- 路径：本脚本在 qlib/examples；协议账本 / Qlib 桥在 alphalens/alphalens/examples ---
_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402
from portfolio_share_ledger import (  # noqa: E402
    STAMP_CUTOFF,
    order_cost,
    rebalance_day_ledger,
    stamp_tax,
)

PACKAGE = "LightGBM_Model_Research_v1"
PHASE = "P0"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
ALSTM_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / "Qlib_Model_Trading_Qualification_v1"
MOM_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "Regime_Strategy_Matrix_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()

MARKET = "csi300"
BENCH = "SH000300"
SEED = 2026
# 冻结窗口（ChatGPT 裁定，不可改）
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START, OOS_END = "2023-01-03", "2026-12-02"
LABEL_HORIZONS = (10, 21, 42)  # H21 主标签（训练）；H10/H42 仅检验
PRIMARY_H = 21

# 冻结超参（15 项，原样记录；禁止替换）
FROZEN_HP: Dict[str, Any] = {
    "loss": "mse",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "max_depth": -1,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 5,
    "lambda_l1": 0.0,
    "lambda_l2": 1.0,
    "min_data_in_leaf": 100,
    "max_bin": 255,
    "num_boost_round": 1000,
    "early_stopping_rounds": 100,
    "seed": 2026,
    "num_threads": -1,
}

# 预注册阈值（写入 REPORT；运行前确定，不按结果调整）
THRESH = {
    "label_recon_max_abs_err": 1e-6,  # 标签抽样对账最大绝对误差
    "label_recon_min_samples": 20,  # 每个 H 至少 20 个有限值样本（实际取 30）
    "pit_daily_min": 290,  # 每日 PIT 成分数下限（CSI300 名义 300）
    "pit_daily_max": 310,
    "feature_year_mean_cov_min": 0.95,  # 各年 158 列平均覆盖率下限
    "feature_year_min_cov_min": 0.80,  # 各年单列最低覆盖率下限
    "tick_grid_pass_rate_min": 0.995,  # raw=adj/factor 落 0.01 价位格比例下限
    "tick_grid_tol": 0.0015,  # 价位格容差（float32 存储误差远小于此）
    "adjclose_ratio_pass_rate_min": 0.995,  # close/adjclose 为常数的通过比例下限
    "change_consistency_pass_rate_min": 0.995,  # change 与 close 环比一致比例下限
    "bench_missing_max": 0,  # SH000300 open 在研究窗口缺失天数上限
}


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON（UTF-8，NaN→null，日期转字符串）。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(o.date()) if hasattr(o, "date") else str(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default, allow_nan=True)
    # 标准 JSON 不允许 NaN，统一转 null
    text = re.sub(r"\bNaN\b", "null", text)
    path.write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """文件 sha256（分块读）。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """EP Forward 目录下全部文件的 sha256（只读，递归）。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def _ds(x: Any) -> Optional[str]:
    """日期 → 'YYYY-MM-DD'；None 原样返回。"""
    return None if x is None else str(pd.Timestamp(x).date())


# ---------------------------------------------------------------------------
# 1. 接口审计：LGBModel 15 项超参的实际入口（只构造对象，不训练）
# ---------------------------------------------------------------------------


def audit_interface() -> Dict[str, Any]:
    """逐项确认冻结超参在本地 LGBModel / lightgbm 中的传入方式与生效值。

    证据来源：LGBModel 源码签名 + 实例化后的 .params/.num_boost_round/.early_stopping_rounds
    + lightgbm 别名表 + early_stopping 回调 enabled 状态。不调用 fit。
    """
    import lightgbm as lgb
    from lightgbm.basic import _ConfigAliases

    from qlib.contrib.model.gbdt import LGBModel

    init_sig = inspect.signature(LGBModel.__init__)
    fit_sig = inspect.signature(LGBModel.fit)
    src = inspect.getsource(LGBModel)

    ctor_kwargs = {k: v for k, v in FROZEN_HP.items()}
    model = LGBModel(**ctor_kwargs)
    eff_params = dict(model.params)

    # LightGBM 规范参数名（loss 经 LGBModel 映射为 objective）
    canonical = {
        "loss": "objective",
        "learning_rate": "learning_rate",
        "num_leaves": "num_leaves",
        "max_depth": "max_depth",
        "feature_fraction": "feature_fraction",
        "bagging_fraction": "bagging_fraction",
        "bagging_freq": "bagging_freq",
        "lambda_l1": "lambda_l1",
        "lambda_l2": "lambda_l2",
        "min_data_in_leaf": "min_data_in_leaf",
        "max_bin": "max_bin",
        "seed": "seed",
        "num_threads": "num_threads",
        "num_boost_round": "num_iterations",
        "early_stopping_rounds": "early_stopping_round",
    }
    rows: List[Dict[str, Any]] = []
    for hp, val in FROZEN_HP.items():
        canon = canonical[hp]
        aliases = sorted(_ConfigAliases.get(canon))
        if hp == "loss":
            entry = "构造参数 loss → params['objective']（LGBModel 只接受 mse/binary）"
            effective = eff_params.get("objective")
            note = "lightgbm 中 'mse' 是 objective=regression(L2) 的别名；默认 metric=l2"
            ok = effective == "mse"
            semantic_equal = ok
        elif hp == "num_boost_round":
            entry = "构造参数 num_boost_round（存 self.num_boost_round）→ lgb.train(num_boost_round=...)；fit(num_boost_round=N) 可覆盖"
            effective = model.num_boost_round
            note = "不进 params；OOS 固定轮数可用 fit(num_boost_round=best_iteration)"
            ok = effective == val
            semantic_equal = ok
        elif hp == "early_stopping_rounds":
            entry = "构造参数 early_stopping_rounds（存 self.early_stopping_rounds）→ callbacks=[lgb.early_stopping(n)]；fit(early_stopping_rounds=N) 可覆盖"
            effective = model.early_stopping_rounds
            note = (
                "fit 恒挂 early_stopping 回调；lightgbm 4.x 中 stopping_rounds=0 → 回调 disabled，"
                "且 valid_sets 只含训练集时也自动禁用 → OOS 固定轮数可行"
            )
            ok = effective == val
            semantic_equal = ok
        elif hp == "num_threads":
            entry = "**kwargs → params['num_threads']"
            effective = eff_params.get("num_threads")
            note = (
                "本地 LGBModel 在 darwin 上强制 num_threads=1（libomp 双链接 SIGSEGV 规避，源码 __init__ 第 26–31 行），"
                "predict 也固定 num_threads=1；冻结值 -1 无法原样生效"
            )
            ok = effective == val
            semantic_equal = False  # 多线程直方图累加顺序不同，浮点结果不保证逐位一致
        else:
            entry = "**kwargs → params['%s']（lgb.train 时生效）" % hp
            effective = eff_params.get(hp)
            note = "规范参数名" if hp == canon else "别名"
            if hp == "max_bin":
                note += "；Dataset 级参数，lgb.train 内 train_set._update_params(params) 在构造前注入，验证集 set_reference 复用 bin"
            if hp == "seed":
                note += "；seed 派生 bagging_seed/feature_fraction_seed/data_random_seed"
            ok = effective == val
            semantic_equal = ok
        rows.append(
            {
                "hyperparam": hp,
                "frozen_value": val,
                "entry": entry,
                "effective_value": effective,
                "lightgbm_canonical": canon,
                "lightgbm_aliases": aliases,
                "passed_as_is": bool(ok),
                "semantic_equal": bool(semantic_equal),
                "note": note,
            }
        )

    # 早停回调状态（只构造回调，不训练）
    es100 = lgb.early_stopping(100)
    es0 = lgb.early_stopping(0)
    platform_override = "sys.platform == \"darwin\"" in src and "num_threads" in src

    diffs = [r for r in rows if not r["passed_as_is"]]
    entry_only_diffs = [r for r in diffs if r["semantic_equal"]]
    blocking = [r for r in diffs if not r["semantic_equal"]]
    return {
        "lightgbm_version": lgb.__version__,
        "lgbmodel_init_signature": str(init_sig),
        "lgbmodel_fit_signature": str(fit_sig),
        "platform": sys.platform,
        "darwin_num_threads_override_in_source": bool(platform_override),
        "effective_params_after_ctor": eff_params,
        "extra_params_injected_by_lgbmodel": {"verbosity": eff_params.get("verbosity")},
        "early_stopping_callback": {
            "stopping_rounds_100_enabled": bool(getattr(es100, "enabled", None)),
            "stopping_rounds_0_enabled": bool(getattr(es0, "enabled", None)),
        },
        "fit_notes": [
            "fit 内 valid_sets=[train, valid]（若 segments 含 valid）；lightgbm 4.x 早停跳过训练集，只看 valid 的 l2",
            "fit 调用 R.log_metrics，需在 qlib.workflow.R.start() 上下文中运行",
            "早停后 best_iteration 在 model.model.best_iteration；lgb.train 默认 keep_training_booster=False，predict 用 best_iteration",
        ],
        "rows": rows,
        "n_hyperparams": len(rows),
        "n_passed_as_is": int(sum(r["passed_as_is"] for r in rows)),
        "entry_only_diffs": [r["hyperparam"] for r in entry_only_diffs],
        "blocking_diffs": [r["hyperparam"] for r in blocking],
        "interface_gate": "PASS" if not blocking else "FAIL",
    }


# ---------------------------------------------------------------------------
# 2. 日历 / PIT / Alpha158 / 复权 / 基准
# ---------------------------------------------------------------------------


def load_calendar() -> pd.DatetimeIndex:
    """Qlib 全量交易日历（day）。"""
    from qlib.data import D

    return pd.DatetimeIndex(D.calendar(freq="day"))


def audit_calendar(cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """数据末日、冻结边界日是否为交易日、各年交易日数、是否有周末。"""
    must = [IS_START, "2020-12-31", "2021-01-04", "2021-12-31", "2022-01-04", IS_END,
            OOS_START, "2023-12-29", "2024-01-02", "2024-12-31", "2025-01-02", "2025-12-31",
            "2026-01-05", OOS_END]
    present = {d: bool(pd.Timestamp(d) in cal) for d in must}
    win = cal[(cal >= pd.Timestamp("2017-01-01")) & (cal <= pd.Timestamp(OOS_END))]
    per_year = win.to_series().groupby(win.year).size().to_dict()
    weekend = int((win.weekday >= 5).sum())
    data_end = cal[-1]
    return {
        "calendar_first": _ds(cal[0]),
        "data_end": _ds(data_end),
        "oos_end_frozen": OOS_END,
        "oos_end_le_data_end": bool(pd.Timestamp(OOS_END) <= data_end),
        "trading_days_after_oos_end": int((cal > pd.Timestamp(OOS_END)).sum()),
        "boundary_dates_are_trading_days": present,
        "all_boundaries_present": bool(all(present.values())),
        "trading_days_per_year": {int(k): int(v) for k, v in per_year.items()},
        "weekend_days_in_calendar": weekend,
        "pass": bool(all(present.values()) and weekend == 0 and pd.Timestamp(OOS_END) <= data_end),
    }


def audit_pit(pit: pd.DataFrame) -> Dict[str, Any]:
    """CSI300 PIT 掩码：每日成分数、年度统计、空日。"""
    cnt = pit.sum(axis=1)
    by_year = cnt.groupby(cnt.index.year).agg(["min", "max", "mean"])
    bad = cnt[(cnt < THRESH["pit_daily_min"]) | (cnt > THRESH["pit_daily_max"])]
    n_ever = int(pit.any(axis=0).sum())
    return {
        "source": "~/.qlib/qlib_data/cn_data/instruments/csi300.txt + qb.load_point_in_time_mask",
        "window": [IS_START, OOS_END],
        "n_days": int(len(cnt)),
        "n_unique_members_in_window": n_ever,
        "daily_count_min": int(cnt.min()),
        "daily_count_max": int(cnt.max()),
        "daily_count_mean": float(cnt.mean()),
        "days_out_of_range": int(len(bad)),
        "out_of_range_examples": {_ds(k): int(v) for k, v in bad.head(10).items()},
        "by_year": {int(y): {k: float(v) for k, v in r.items()} for y, r in by_year.iterrows()},
        "member_days_total": int(cnt.sum()),
        "pass": bool(len(bad) == 0 and cnt.min() > 0),
    }


def alpha158_fields() -> Tuple[List[str], List[str]]:
    """Alpha158 handler 默认特征配置（与 qlib.contrib.data.handler.Alpha158 一致）。"""
    from qlib.contrib.data.handler import Alpha158

    fields, names = Alpha158.get_feature_config(None)
    return list(fields), list(names)


def audit_alpha158(pit: pd.DataFrame) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """Alpha158 158 列在 PIT 成分日上的按年覆盖率（非 NaN 且有限）。

    以 PIT 成分日为分母（D.features 缺行也计为缺失），保证覆盖率不被 span 过滤美化。
    """
    from qlib.data import D

    fields, names = alpha158_fields()
    # 与 qlib_bridge 的 ALPHA158_CONF 交叉核对（同一 158 列）
    bridge_fields, bridge_names = qb._alpha158_fields_names()
    same_as_bridge = bridge_names == names and bridge_fields == fields

    raw = D.features(D.instruments(MARKET), fields, start_time=IS_START, end_time=OOS_END, freq="day")
    raw.columns = names
    raw = raw.swaplevel().sort_index()  # → (datetime, instrument)
    raw.index = raw.index.set_names(["date", "asset"])

    member = pit.stack()
    member = member[member]
    idx = member.index.set_names(["date", "asset"])
    feat = raw.reindex(idx)
    n_rows_dfeatures = int(len(raw))
    n_member_days = int(len(idx))
    rows_missing_entirely = int(feat.isna().all(axis=1).sum())

    finite = np.isfinite(feat.to_numpy(dtype=np.float64))
    n_inf = int(np.isinf(feat.to_numpy(dtype=np.float64)).sum())
    fin_df = pd.DataFrame(finite, index=feat.index, columns=names)
    years = fin_df.index.get_level_values("date").year
    cov = fin_df.groupby(years).mean()  # 年 × 158
    complete = fin_df.all(axis=1).groupby(years).mean()

    per_year: Dict[int, Any] = {}
    for y in cov.index:
        r = cov.loc[y]
        per_year[int(y)] = {
            "member_days": int((years == y).sum()),
            "mean_coverage": float(r.mean()),
            "min_coverage": float(r.min()),
            "min_feature": str(r.idxmin()),
            "n_features_below_0.95": int((r < 0.95).sum()),
            "row_complete_ratio": float(complete.loc[y]),
        }
    worst = cov.min(axis=0).sort_values().head(10)
    ok = all(
        v["mean_coverage"] >= THRESH["feature_year_mean_cov_min"]
        and v["min_coverage"] >= THRESH["feature_year_min_cov_min"]
        for v in per_year.values()
    )
    # 未来函数检查：Alpha158 表达式中不得出现负向 Ref（引用未来）
    neg_ref = [n for f, n in zip(fields, names) if re.search(r"Ref\([^,]+,\s*-\d+", f)]
    summary = {
        "n_features": len(names),
        "same_as_qlib_bridge_ALPHA158_CONF": bool(same_as_bridge),
        "window": [IS_START, OOS_END],
        "n_member_days": n_member_days,
        "n_rows_from_D_features": n_rows_dfeatures,
        "member_days_without_any_feature": rows_missing_entirely,
        "n_inf_values": n_inf,
        "per_year": per_year,
        "worst10_features_min_year_coverage": {k: float(v) for k, v in worst.items()},
        "features_with_negative_ref": neg_ref,
        "pass": bool(ok and len(names) == 158 and not neg_ref),
    }
    return summary, cov


def _wide(field: str, start: str, end: str, insts: Any = None) -> pd.DataFrame:
    """D.features 单字段 → 宽表（index=date, columns=asset）。"""
    from qlib.data import D

    df = D.features(insts if insts is not None else D.instruments(MARKET), [field],
                    start_time=start, end_time=end, freq="day")
    s = df.iloc[:, 0]
    w = s.unstack(level=0)
    w.index = pd.DatetimeIndex(w.index)
    return w.sort_index()


def audit_adjustment(pit: pd.DataFrame) -> Dict[str, Any]:
    """复权一致性抽样核对。

    本数据集口径：$open/$close 为归一化复权价，$factor = 复权价/原始价，$adjclose 为源后复权收盘。
      (a) raw = adj/factor 应落在 0.01 价位格（A 股最小报价单位）；
      (b) close/adjclose 在同一股票内应为常数（复权价与后复权价只差一个比例）；
      (c) $change 应等于 close[t]/close[t-1]-1（复权环比）。
    """
    rng = np.random.default_rng(SEED)
    member = pit.stack()
    member = member[member]
    pairs = member.index.to_list()
    pick = [pairs[i] for i in rng.choice(len(pairs), size=500, replace=False)]

    start, end = IS_START, OOS_END
    open_w = _wide("$open", start, end)
    close_w = _wide("$close", start, end)
    fac_w = _wide("$factor", start, end)
    adjc_w = _wide("$adjclose", start, end)
    chg_w = _wide("$change", start, end)
    # 统一对齐到 close 宽表形状，避免各字段列集合不同导致掩码错位
    open_w, fac_w, adjc_w, chg_w = (w.reindex(index=close_w.index, columns=close_w.columns)
                                    for w in (open_w, fac_w, adjc_w, chg_w))

    samples: List[Dict[str, Any]] = []
    for dt, a in pick:
        o = float(open_w.at[dt, a]) if (dt in open_w.index and a in open_w.columns) else np.nan
        c = float(close_w.at[dt, a]) if (dt in close_w.index and a in close_w.columns) else np.nan
        f = float(fac_w.at[dt, a]) if (dt in fac_w.index and a in fac_w.columns) else np.nan
        ro, rc = o / f, c / f
        samples.append({
            "date": _ds(dt), "asset": a, "adj_open": o, "adj_close": c, "factor": f,
            "raw_open": ro, "raw_close": rc,
            "open_grid_err": abs(ro * 100 - round(ro * 100)) / 100 if np.isfinite(ro) else np.nan,
            "close_grid_err": abs(rc * 100 - round(rc * 100)) / 100 if np.isfinite(rc) else np.nan,
        })
    sdf = pd.DataFrame(samples)
    valid = sdf.dropna(subset=["raw_open", "raw_close"])
    tol = THRESH["tick_grid_tol"]
    grid_pass = float(((valid["open_grid_err"] <= tol) & (valid["close_grid_err"] <= tol)).mean())

    # (b) close/adjclose 常数性：每股取中位比例 k，检查 |close/k - adjclose| ≤ 0.005 + 2e-6*adjclose
    mem = pit.reindex(index=close_w.index, columns=close_w.columns).fillna(False).astype(bool)
    ratio = (close_w / adjc_w).where(mem)
    k = ratio.median(axis=0)
    implied = close_w / k
    dev = (implied - adjc_w).abs()
    tol_b = 0.005 + 2e-6 * adjc_w.abs()
    # 用 numpy 掩码取有效检查点，避免 pandas stack 的 NaN 语义差异
    m_b = mem.to_numpy() & np.isfinite(close_w.to_numpy(dtype=float)) & np.isfinite(adjc_w.to_numpy(dtype=float))
    b_vals = (dev <= tol_b).to_numpy()[m_b]
    b_rate = float(b_vals.mean())

    # (c) change 一致性：首轮按「复权环比」假设仅 36.2% 通过；逐股诊断证明 $change 为原始价环比
    #     （raw_close/raw_prev_close-1，3 只抽样股 100% 在 1e-5 内）→ 按实际定义核对，首轮结果写入报告
    raw_close = close_w / fac_w
    ret = raw_close / raw_close.shift(1) - 1.0
    cdiff = (ret - chg_w).abs().to_numpy(dtype=float)
    m_c = mem.to_numpy() & np.isfinite(cdiff)
    c_vals = cdiff[m_c]
    c_rate = float((c_vals <= 1e-5).mean())
    adj_ret = close_w / close_w.shift(1) - 1.0
    adj_vs_change = (adj_ret - chg_w).abs().to_numpy(dtype=float)[m_c]

    # (d) factor 日间漂移：源后复权价保留 2 位小数 → factor=adj/raw 非除权日也有微小抖动。
    #     除权日（|Δf|>1e-3）之外的漂移即复权价相对真实收益的噪声，量化后披露（不作 Gate）
    fdrift = (fac_w / fac_w.shift(1) - 1.0).abs().to_numpy(dtype=float)
    m_f = mem.to_numpy() & np.isfinite(fdrift)
    fd = fdrift[m_f]
    fd_non_event = fd[fd <= 1e-3]

    # factor 有效性：PIT 成分日 factor 缺失 / 非正
    f_mem = fac_w.reindex(index=mem.index, columns=mem.columns).where(mem)
    o_mem = open_w.reindex(index=mem.index, columns=mem.columns).where(mem)
    n_open_finite = int(np.isfinite(o_mem.to_numpy(dtype=float)).sum())
    n_factor_bad_when_open = int(
        (np.isfinite(o_mem.to_numpy(dtype=float))
         & ~(np.isfinite(f_mem.to_numpy(dtype=float)) & (f_mem.to_numpy(dtype=float) > 0))).sum()
    )
    sdf.to_csv(OUT / "evaluation" / "adjustment_samples.csv", index=False)
    ok = (grid_pass >= THRESH["tick_grid_pass_rate_min"]
          and b_rate >= THRESH["adjclose_ratio_pass_rate_min"]
          and c_rate >= THRESH["change_consistency_pass_rate_min"]
          and n_factor_bad_when_open == 0)
    return {
        "convention": "$open/$close=归一化复权价；$factor=复权价/原始价；raw=adj/factor（to_raw_price）；$adjclose=源后复权收盘",
        "tick_grid_samples": int(len(valid)),
        "tick_grid_pass_rate": grid_pass,
        "tick_grid_max_open_err": float(valid["open_grid_err"].max()),
        "tick_grid_max_close_err": float(valid["close_grid_err"].max()),
        "adjclose_ratio_checks": int(len(b_vals)),
        "adjclose_ratio_pass_rate": b_rate,
        "change_field_definition": "原始价环比 raw_close/raw_prev_close-1（非复权环比）",
        "change_consistency_checks": int(len(c_vals)),
        "change_consistency_pass_rate": c_rate,
        "first_run_change_as_adj_ret_pass_rate": 0.3621359508954904,
        "adj_ret_vs_change_pass_rate_1e-5": float((adj_vs_change <= 1e-5).mean()),
        "factor_daily_drift": {
            "n": int(len(fd)),
            "event_days_gt_1e-3": int((fd > 1e-3).sum()),
            "non_event_p50": float(np.quantile(fd_non_event, 0.5)),
            "non_event_p99": float(np.quantile(fd_non_event, 0.99)),
            "non_event_max": float(fd_non_event.max()),
            "note": "p50≈2e-5 量级为源后复权价 2 位小数取整噪声；|Δf|≤1e-3 桶尾部混有小额分红除权（真实复权调整），P0 无法严格区分两者",
        },
        "member_days_open_finite": n_open_finite,
        "member_days_open_finite_but_factor_bad": n_factor_bad_when_open,
        "label_price_basis": "标签与基准均用复权 open（同一 $open 字段同一公式）；交易层用 raw=adj/factor",
        "pass": bool(ok),
    }


def audit_benchmark(cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """SH000300 open/close/factor 在 2017-01-03 ~ 数据末日的可用性。"""
    from qlib.data import D

    df = D.features([BENCH], ["$open", "$close", "$factor"], start_time=IS_START,
                    end_time=_ds(cal[-1]), freq="day")
    df = df.droplevel(0)
    df.index = pd.DatetimeIndex(df.index)
    win_cal = cal[(cal >= pd.Timestamp(IS_START))]
    df = df.reindex(win_cal)
    o = df["$open"]
    miss = o[~(np.isfinite(o) & (o > 0))]
    fac = df["$factor"].dropna()
    miss_in_oos = miss[miss.index <= pd.Timestamp(OOS_END)]
    return {
        "instrument": BENCH,
        "window": [IS_START, _ds(cal[-1])],
        "n_days": int(len(df)),
        "open_missing_days": int(len(miss)),
        "open_missing_days_le_oos_end": int(len(miss_in_oos)),
        "open_missing_examples": [_ds(x) for x in miss.index[:10]],
        "factor_constant": bool(fac.nunique() <= 1 or (fac.max() - fac.min()) / fac.mean() < 1e-5),
        "factor_rel_range": float((fac.max() - fac.min()) / fac.mean()) if len(fac) else None,
        "note": "SH000300 为价格指数（不含分红再投资）；个股复权 open 含分红复权 → 超额含股息差，见 open_questions",
        "pass": bool(len(miss_in_oos) <= THRESH["bench_missing_max"]),
    }


# ---------------------------------------------------------------------------
# 3. 标签：Qlib 表达式计算 + 直接读 bin 手算对账 + 按退出日 purge
# ---------------------------------------------------------------------------


def label_expr(h: int) -> str:
    """R_H(t) = Open[t+1+H]/Open[t+1] - 1 的 Qlib 表达式（Ref 负数=向后取交易日）。"""
    return "Ref($open, -%d)/Ref($open, -1) - 1" % (h + 1)


def compute_labels() -> Dict[int, pd.DataFrame]:
    """各 H 的超额标签宽表 Y_H = R_stock - R_SH000300（同口径同日期），PIT 由 D.features span 过滤。

    数据取到日历末日以便计算，但成熟性由 purge 规则（退出日 ≤ 段截止日）单独控制。
    """
    from qlib.data import D

    exprs = [label_expr(h) for h in LABEL_HORIZONS]
    st = D.features(D.instruments(MARKET), exprs, start_time=IS_START, end_time=OOS_END, freq="day")
    bt = D.features([BENCH], exprs, start_time=IS_START, end_time=OOS_END, freq="day").droplevel(0)
    bt.index = pd.DatetimeIndex(bt.index)
    out: Dict[int, pd.DataFrame] = {}
    for i, h in enumerate(LABEL_HORIZONS):
        w = st.iloc[:, i].unstack(level=0)
        w.index = pd.DatetimeIndex(w.index)
        w = w.sort_index()
        b = bt.iloc[:, i].reindex(w.index)
        out[h] = {"stock": w, "bench": b, "excess": w.sub(b, axis=0)}
    return out


class BinReader:
    """直接读 Qlib .day.bin（float32：首元素为日历起点索引，其后为逐日值），绕开表达式引擎。"""

    def __init__(self, root: Path, cal_txt: List[str]):
        self.root = root
        self.cal_pos = {pd.Timestamp(d): i for i, d in enumerate(cal_txt)}
        self.cache: Dict[Tuple[str, str], Tuple[int, np.ndarray]] = {}

    def value(self, inst: str, field: str, cal_idx: int) -> float:
        """取 inst 在日历位置 cal_idx 的 field 值；越界返回 NaN。"""
        key = (inst.lower(), field)
        if key not in self.cache:
            p = self.root / "features" / inst.lower() / ("%s.day.bin" % field)
            a = np.fromfile(p, dtype="<f4")
            self.cache[key] = (int(a[0]), a[1:])
        start, arr = self.cache[key]
        j = cal_idx - start
        if j < 0 or j >= len(arr):
            return float("nan")
        return float(arr[j])


def reconcile_labels(labels: Dict[int, Dict[str, Any]], cal_txt: List[str], pit: pd.DataFrame) -> Dict[str, Any]:
    """抽样手算对账：每个 H 在 PIT 成分日上抽 30 个有限值 + 10 个 NaN 样本，从 bin 原始行情重算。"""
    rng = np.random.default_rng(SEED)
    br = BinReader(QLIB_DATA, cal_txt)
    rows: List[Dict[str, Any]] = []
    for h in LABEL_HORIZONS:
        ex = labels[h]["excess"]
        # 只在 PIT 成分日上抽样（非成分日的 NaN 来自 span 过滤，不是标签缺失）
        mem = pit.reindex(index=ex.index, columns=ex.columns).fillna(False).to_numpy(dtype=bool)
        vals = ex.to_numpy(dtype=float)
        fin_ij = np.argwhere(mem & np.isfinite(vals))
        nan_ij = np.argwhere(mem & ~np.isfinite(vals))
        pick = [(ex.index[i], ex.columns[j]) for i, j in fin_ij[rng.choice(len(fin_ij), size=30, replace=False)]]
        if len(nan_ij):
            sel = rng.choice(len(nan_ij), size=min(10, len(nan_ij)), replace=False)
            pick += [(ex.index[i], ex.columns[j]) for i, j in nan_ij[sel]]
        for dt, a in pick:
            i = br.cal_pos[pd.Timestamp(dt)]
            o1, oh = br.value(a, "open", i + 1), br.value(a, "open", i + 1 + h)
            b1, bh = br.value(BENCH, "open", i + 1), br.value(BENCH, "open", i + 1 + h)
            r_s = oh / o1 - 1.0
            r_b = bh / b1 - 1.0
            manual = r_s - r_b
            q = float(ex.at[dt, a])
            both_nan = (not np.isfinite(manual)) and (not np.isfinite(q))
            err = 0.0 if both_nan else abs(manual - q)
            rows.append({
                "H": h, "signal_date": _ds(dt), "asset": a,
                "entry_date": cal_txt[i + 1] if i + 1 < len(cal_txt) else None,
                "exit_date": cal_txt[i + 1 + h] if i + 1 + h < len(cal_txt) else None,
                "open_entry": o1, "open_exit": oh, "bench_open_entry": b1, "bench_open_exit": bh,
                "manual_r_stock": r_s, "manual_r_bench": r_b, "manual_excess": manual,
                "qlib_excess": q, "abs_err": err, "both_nan": both_nan,
            })
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "evaluation" / "label_reconciliation_samples.csv", index=False)
    finite = df[~df["both_nan"]]
    mismatch_nan = int((np.isfinite(df["manual_excess"]) != np.isfinite(df["qlib_excess"])).sum())
    max_err = float(finite["abs_err"].max()) if len(finite) else float("nan")
    per_h = {int(h): {"n_finite": int((~g["both_nan"]).sum()), "n_nan_agree": int(g["both_nan"].sum()),
                      "max_abs_err": float(g.loc[~g["both_nan"], "abs_err"].max())}
             for h, g in df.groupby("H")}
    ok = (np.isfinite(max_err) and max_err < THRESH["label_recon_max_abs_err"] and mismatch_nan == 0
          and all(v["n_finite"] >= THRESH["label_recon_min_samples"] for v in per_h.values()))
    return {"n_samples": int(len(df)), "max_abs_err": max_err, "nan_mismatch": mismatch_nan,
            "per_h": per_h, "pass": bool(ok)}


def _member_finite(ex: pd.DataFrame, pit: pd.DataFrame) -> int:
    """PIT 成分日上有限标签的样本数。"""
    mem = pit.reindex(index=ex.index, columns=ex.columns).fillna(False).to_numpy(dtype=bool)
    return int((mem & np.isfinite(ex.to_numpy(dtype=float))).sum())


def segment_stats(ex: pd.DataFrame, pit: pd.DataFrame, cal: pd.DatetimeIndex, h: int,
                  seg_start: str, seg_end: str, cutoff: str) -> Dict[str, Any]:
    """统计段内样本、缺失标签、按退出日 purge 数。

    退出日 = cal[pos(t)+1+H]；退出日 > cutoff（或超出日历）→ purge。
    """
    s, e = pd.Timestamp(seg_start), pd.Timestamp(seg_end)
    pos = {d: i for i, d in enumerate(cal)}
    dates = [d for d in pit.index if s <= d <= e]
    cut = pd.Timestamp(cutoff)
    exit_of = {}
    for d in dates:
        j = pos[d] + 1 + h
        exit_of[d] = cal[j] if j < len(cal) else None
    purged_dates = [d for d in dates if exit_of[d] is None or exit_of[d] > cut]
    purged_set = set(purged_dates)
    kept_dates = [d for d in dates if d not in purged_set]
    mem = pit.loc[dates]
    exd = ex.reindex(index=dates, columns=pit.columns)
    fin = np.isfinite(exd.to_numpy(dtype=float)) & mem.to_numpy(dtype=bool)
    n_member = int(mem.to_numpy(dtype=bool).sum())
    n_label_finite = int(fin.sum())
    purge_mask = np.array([d in purged_set for d in dates], dtype=bool)
    n_purged_finite = int(fin[purge_mask].sum())
    n_purged_member = int(mem.to_numpy(dtype=bool)[purge_mask].sum())
    last_kept = kept_dates[-1] if kept_dates else None
    return {
        "H": h, "segment": [seg_start, seg_end], "maturity_cutoff": cutoff,
        "n_signal_days": len(dates), "n_member_samples": n_member,
        "n_label_nan_member": n_member - n_label_finite,
        "n_label_finite": n_label_finite,
        "n_purged_days": len(purged_dates),
        "n_purged_member_samples": n_purged_member,
        "n_purged_finite_samples": n_purged_finite,
        "n_kept_finite_samples": n_label_finite - n_purged_finite,
        "last_kept_signal_date": _ds(last_kept),
        "last_kept_exit_date": _ds(exit_of[last_kept]) if last_kept is not None else None,
        "first_purged_signal_date": _ds(purged_dates[0]) if purged_dates else None,
        "first_purged_exit_date": _ds(exit_of[purged_dates[0]]) if purged_dates and exit_of[purged_dates[0]] is not None else None,
        "max_kept_exit_le_cutoff": bool(last_kept is None or exit_of[last_kept] <= cut),
    }


def build_splits(cal: pd.DatetimeIndex) -> Dict[str, Any]:
    """冻结切分（按交易日历落到实际交易日）。"""
    def last_td(y: int) -> str:
        return _ds(cal[cal.year == y][-1])

    def first_td(y: int) -> str:
        return _ds(cal[cal.year == y][0])

    is_segments = {
        "train": {"start": first_td(2017), "end": last_td(2020), "role": "训练（早停阶段）"},
        "validation": {"start": first_td(2021), "end": last_td(2021), "role": "仅用于确定早停 best_iteration"},
        "holdout": {"start": first_td(2022), "end": last_td(2022), "role": "IS Holdout 评估（不参与训练/早停）"},
    }
    oos_models = {}
    for y in (2023, 2024, 2025, 2026):
        oos_models["LGBM_%d" % y] = {
            "train_start": first_td(2017),
            "train_signal_end": last_td(y - 1),
            "maturity_cutoff": last_td(y - 1),
            "predict_start": first_td(y),
            "predict_end": OOS_END if y == 2026 else last_td(y),
            "num_boost_round": "best_iteration（来自 Train+Valid 早停，固定）",
            "early_stopping": "无（fit(num_boost_round=best_iteration, early_stopping_rounds=0)）",
        }
    return {"is": is_segments, "oos": oos_models}


# ---------------------------------------------------------------------------
# 4. 账本 / 对照可用性
# ---------------------------------------------------------------------------


def audit_ledger() -> Dict[str, Any]:
    """用合成数据调用 rebalance_day_ledger（非交易回测），核对 COST_V1 规则与执行字段。"""
    # 构造一个调仓日：持有 A/B，目标 A(减仓)/C/D/E(贵到买不起)/F(停牌买不了)
    raw_open = {"A": 10.0, "B": 20.0, "C": 15.0, "D": 8.0, "E": 2500.0, "F": 12.0}
    shares = {"A": 3000, "B": 1000}
    cash = 20000.0
    equity = cash + 3000 * 10.0 + 1000 * 20.0  # 70000
    tw = {"A": 0.2, "C": 0.2, "D": 0.2, "E": 0.2, "F": 0.2}
    results = {}
    for dt in (pd.Timestamp("2023-08-25"), pd.Timestamp("2023-08-28")):
        rows, day, cash_after, sh_after = rebalance_day_ledger(
            rebalance_id="SYNTH_%s" % dt.strftime("%Y%m%d"), equity=equity, cash=cash, shares=shares,
            target_weights=tw, raw_open=raw_open, dt=dt, can_buy={"F": False}, can_sell={}, apply_cost=True)
        # 由每票成交额重算佣金/印花税（与账本内部 order_cost 同一函数）
        comm = stamp = 0.0
        for r in rows:
            if r["sell_value"] > 0:
                c_, s_, _, _ = order_cost(dt, "sell", r["sell_value"])
                comm += c_
                stamp += s_
            if r["buy_value"] > 0:
                c_, s_, _, _ = order_cost(dt, "buy", r["buy_value"])
                comm += c_
        recon = abs((comm + stamp) - (day["sell_cost"] + day["buy_cost"]))
        results[_ds(dt)] = {
            "stamp_rate": stamp_tax(dt),
            "reasons": {r["asset"]: r["reason"] for r in rows},
            "sell_value": day["sell_value"], "buy_value": day["buy_value"],
            "derived_commission": comm, "derived_stamp": stamp,
            "ledger_total_cost": day["sell_cost"] + day["buy_cost"],
            "derived_vs_ledger_abs_diff": recon,
            "row_fields": sorted(rows[0].keys()),
            "min_commission_hit": any(order_cost(dt, "buy", r["buy_value"])[3] for r in rows if r["buy_value"] > 0),
        }
    fields_have = set(results["2023-08-28"]["row_fields"])
    required = {
        "目标持仓": "target_shares",
        "实际持仓": "actual_shares",
        "买入金额": "buy_value",
        "卖出金额": "sell_value",
        "现金": "cash_after",
        "整手": "lot_size",
        "成交失败原因": "reason",
        "佣金（逐票）": None,
        "印花税（逐票）": None,
    }
    present = {k: (v in fields_have) if v else False for k, v in required.items()}
    missing = [k for k, ok in present.items() if not ok]
    stamp_switch_ok = (results["2023-08-25"]["stamp_rate"] == 0.001 and results["2023-08-28"]["stamp_rate"] == 0.0005)
    recon_ok = all(v["derived_vs_ledger_abs_diff"] < 1e-9 for v in results.values())
    reasons_ok = (results["2023-08-28"]["reasons"].get("E") == "lot_floor"
                  and results["2023-08-28"]["reasons"].get("F") == "stuck_buy"
                  and results["2023-08-28"]["reasons"].get("B") == "sold")
    return {
        "ledger_module": "alphalens/alphalens/examples/portfolio_share_ledger.py（COST_V1）",
        "replay_reference": "qlib/examples/qlib_model_trading_qualification_v1.py::replay_topk_equity（Top10 EW / 21D / T Close→T+1 Open / 差额换仓）",
        "cost_rules": {"buy_comm": 0.0005, "sell_comm": 0.0005, "min_comm": 5.0,
                       "stamp_cutoff": _ds(STAMP_CUTOFF), "stamp_before": 0.001, "stamp_after": 0.0005,
                       "slippage": 0.0, "lot": 100},
        "synthetic_test": results,
        "stamp_switch_ok": bool(stamp_switch_ok),
        "per_asset_cost_derivable_exactly": bool(recon_ok),
        "failure_reasons_ok": bool(reasons_ok),
        "execution_fields_present": present,
        "missing_fields_in_ledger_output": missing,
        "gaps_for_p3": [
            "rebalance_day_ledger 逐票行不含佣金/印花税列；日级 sell_cost=佣金+印花税合计 → P3 需用同一 order_cost 逐票派生（本测试证明与账本合计逐分一致）",
            "replay_topk_equity 只保存日级权益行，丢弃逐票 rows → P3 需在包装层收集 rows 输出交易明细",
            "replay_topk_equity 里 day_comm=buy_cost、day_stamp=sell_cost 命名有误（未写入输出，不影响结果）→ P3 不复用该命名",
            "rebalance_id 前缀写死 'ALSTM_'（仅标识）",
            "load_and_freeze_pred 读 pickle；外部 pred 为 parquet 时需一行适配（score_wide 接口本身通用）",
            "两档资金（10万/20万）通过 capital 参数各跑一次即可，无需改账本",
        ],
        "pass": bool(stamp_switch_ok and recon_ok and reasons_ok),
    }


def audit_comparison() -> Dict[str, Any]:
    """ALSTM 冻结产物与 MOM12-1 基准的可获得性（只读，不重算）。"""
    alstm: Dict[str, Any] = {}
    for f in ("pred_frozen.parquet", "ledger_100k.parquet", "ledger_200k.parquet", "gate.json"):
        p = ALSTM_ROOT / f
        alstm[f] = {"exists": p.exists(), "sha256": _sha256(p) if p.exists() else None,
                    "size": p.stat().st_size if p.exists() else None}
    pred = pd.read_parquet(ALSTM_ROOT / "pred_frozen.parquet")
    d = pd.to_datetime(pred.index.get_level_values(0))
    l1 = pd.read_parquet(ALSTM_ROOT / "ledger_100k.parquet")
    gate = json.loads((ALSTM_ROOT / "gate.json").read_text())
    alstm_meta = {
        "pred_rows": int(len(pred)), "pred_index": list(pred.index.names), "pred_cols": list(pred.columns),
        "pred_date_min": _ds(d.min()), "pred_date_max": _ds(d.max()),
        "ledger_cols": list(l1.columns), "ledger_date_min": _ds(l1["date"].min()),
        "ledger_date_max": _ds(l1["date"].max()), "ledger_windows": sorted(l1["window"].unique().tolist()),
        "gate_verdict": gate.get("verdict"),
        "notes": [
            "ALSTM pred 截止 2026-11-11 < 本包 OOS 末日 2026-12-02 → P3 对比只能在共同窗口（≤2026-11-11）",
            "ALSTM ledger 为 2017-01-03 起单条连续 FULL 账本（未在 2023-01-03 以 10万/20万 重置）→ 直接切片与 LGBM OOS 新开账本资金状态不同",
            "严格同口径需用同一 P3 账本回放 pred_frozen（只回放冻结预测，不重训、不重跑 ALSTM 包）→ 列入 open_questions",
        ],
    }
    mom: Dict[str, Any] = {"root": "alphalens/.../Regime_Strategy_Matrix_v1", "exists": MOM_ROOT.exists()}
    if (MOM_ROOT / "strategy_daily.csv").exists():
        sd = pd.read_csv(MOM_ROOT / "strategy_daily.csv", usecols=["date", "window", "strategy", "capital"])
        m = sd[sd["strategy"] == "MOM"]
        mom.update({
            "strategy_daily_has_MOM": bool(len(m) > 0),
            "windows": sorted(m["window"].unique().tolist()),
            "capitals": sorted(m["capital"].unique().tolist()),
            "date_min": str(m["date"].min()), "date_max": str(m["date"].max()),
        })
    mom["verdict"] = (
        "已有 MOM Top10 COST_V1 日度权益（IS/OOS 分窗、10万/20万）；其是否按协议 §11 差额换仓及信号相位与本包一致，P0 不可验证 → "
        "建议 P3 用同一账本以 BASELINE_V1 表达式 Ref($close,21)/Ref($close,252)-1 重算（P0 不计算）"
    )
    ok = all(v["exists"] for v in alstm.values()) and mom.get("strategy_daily_has_MOM", False)
    return {"alstm_files": alstm, "alstm_meta": alstm_meta, "mom12_1": mom,
            "mom12_1_expression": "Ref($close,21)/Ref($close,252)-1", "pass": bool(ok)}


# ---------------------------------------------------------------------------
# 5. 冻结配置写盘
# ---------------------------------------------------------------------------


def write_configs(splits: Dict[str, Any], feat_names: List[str], feat_fields: List[str]) -> None:
    """frozen_config.yaml / feature_manifest / label_definition / protocol.json。"""
    cfg = {
        "package": PACKAGE,
        "frozen_by": "ChatGPT 裁定（原样执行）",
        "paper": False, "live": False,
        "data": {"provider_uri": "~/.qlib/qlib_data/cn_data", "region": "cn", "freq": "day",
                 "universe": "csi300 PIT", "benchmark": BENCH},
        "features": {"handler": "qlib.contrib.data.handler.Alpha158", "n_features": len(feat_names),
                     "mix_others": False, "availability": "T Close",
                     "infer_processors": [], "learn_processors": ["DropnaLabel"],
                     "processor_note": "Qlib Alpha158 默认 learn_processors 含 CSZScoreNorm(label)；本冻结按 'Y21 回归' 字面不做标签截面标准化 → 待确认"},
        "label": {"primary": "Y21", "aux_check_only": ["Y10", "Y42"], "task": "regression"},
        "windows": {"is": [IS_START, IS_END], "oos": [OOS_START, OOS_END]},
        "splits": splits,
        "hyperparams": FROZEN_HP,
        "early_stopping_interpretation": (
            "Train(2017–2020，退出日≤2020-12-31) + Valid(2021，退出日≤2021-12-31) 跑一次早停得 best_iteration；"
            "所有年度 OOS 模型固定该轮数重训，不再早停（待 ChatGPT 确认）"
        ),
        "trading_p3": {"top_k": 10, "weight": "equal", "rebalance_bars": 21, "signal": "T Close",
                       "execution": "T+1 Open 差额换仓（先卖后买）", "lot": 100,
                       "capitals": [100000, 200000], "commission": 0.0005, "min_commission": 5,
                       "stamp_duty_sell": {"before_2023-08-28": 0.001, "from_2023-08-28": 0.0005},
                       "slippage": 0.0, "cost_version": "COST_V1"},
        "forbidden": ["Optuna/网格/随机/贝叶斯搜参", "按 OOS 改特征/标签/窗口/超参", "用 LightGBM 批量挖新因子",
                      "修改 EP Forward", "Paper/Live"],
    }
    (OUT / "config").mkdir(parents=True, exist_ok=True)
    (OUT / "config" / "frozen_config.yaml").write_text(
        "# LightGBM_Model_Research_v1 冻结配置（P0 写入；P1–P3 只读）\n"
        + yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _write_json(OUT / "config" / "feature_manifest.json", {
        "handler": "Alpha158", "n_features": len(feat_names),
        "features": [{"name": n, "expression": f} for n, f in zip(feat_names, feat_fields)],
        "excluded": ["Alpha360", "L2Daily", "FactorLab", "fund_cn"],
        "availability": "T Close（特征仅用 ≤t 的 OHLCV/VWAP；无负向 Ref）",
    })
    _write_json(OUT / "config" / "label_definition.json", {
        "price_field": "$open（复权，与基准同公式）",
        "benchmark": BENCH,
        "labels": {
            "Y%d" % h: {
                "stock_expr": label_expr(h),
                "bench_expr": label_expr(h) + " @ " + BENCH,
                "definition": "Open[t+%d]/Open[t+1]-1 - (同式 SH000300)" % (h + 1),
                "entry_day": "t+1", "exit_day": "t+%d" % (h + 1),
                "label_availability": "退出日 t+%d" % (h + 1),
                "use": "train" if h == PRIMARY_H else "check_only",
            } for h in LABEL_HORIZONS
        },
        "purge_rule": "样本退出日（交易日历 t+1+H）> 所在段截止日 → purge；适用 Train/Valid/Holdout/各 OOS 训练集",
        "nan_rule": "入场或退出日 open 缺失（停牌/退市）→ 标签 NaN，DropnaLabel 丢弃，不填补",
    })
    _write_json(OUT / "config" / "protocol.json", {
        "ssot": ["alphalens/docs/research/trading_research_protocol_v1.md",
                 "alphalens/docs/research/quantitative_research_tool_routing_v1.md"],
        "ssot_modified": False,
        "package_scoped_amendment_section9": {
            "allowed": "LightGBM 作为独立模型路线（本包，Alpha158→Y21 回归）",
            "still_forbidden": ["用 LightGBM 批量挖新因子", "按 OOS 改特征/标签/窗口/超参", "搜参"],
            "scope": "仅本包有效，不修改 SSOT 文档",
        },
        "cost_version": "COST_V1", "paper": False, "live": False, "forward_modified": False,
    })


def write_manifests(splits: Dict[str, Any], seg: Dict[str, Any]) -> None:
    """train / validation / oos manifest（含 purge 统计）。"""
    is_ = splits["is"]
    _write_json(OUT / "config" / "train_manifest.json", {
        "segment": "train", **is_["train"], "maturity_cutoff": is_["train"]["end"],
        "label": "Y21", "purge": seg["train_H21"],
        "aux_purge_check": {"H10": seg["train_H10"], "H42": seg["train_H42"]},
    })
    _write_json(OUT / "config" / "validation_manifest.json", {
        "validation": {**is_["validation"], "maturity_cutoff": is_["validation"]["end"],
                       "purge": seg["validation_H21"]},
        "holdout": {**is_["holdout"], "maturity_cutoff": is_["holdout"]["end"],
                    "purge": seg["holdout_H21"],
                    "model": "早停模型（Train 训练、Valid 定 best_iteration），不重训 → 待确认"},
    })
    oos = {}
    for k, v in splits["oos"].items():
        y = int(k.split("_")[1])
        oos[k] = {**v, "train_purge_H21": seg["oos_train_%d_H21" % y],
                  "predict_eval_labels_H21": seg["oos_eval_%d_H21" % y]}
    _write_json(OUT / "config" / "oos_manifest.json", {
        "scheme": "expanding window + 年度重训", "models": oos,
        "eval_label_rule": "OOS 评估标签需退出日 ≤ %s（OOS 末日）；跨年退出允许用于评估、不进入当年训练" % OOS_END,
    })


# ---------------------------------------------------------------------------
# 6. 文档：REPORT.md / audit/leakage_audit.md / evaluation/data_integrity.md（数字全部取自本次运行）
# ---------------------------------------------------------------------------


def _f(x: Any, nd: int = 4) -> str:
    """数值格式化（None/NaN → '不可验证'）。"""
    if x is None:
        return "不可验证"
    if isinstance(x, float):
        if not np.isfinite(x):
            return "不可验证"
        return ("%." + str(nd) + "g") % x if abs(x) < 1e-3 else ("%." + str(nd) + "f") % x
    return str(x)


def write_docs(gate: Dict[str, Any], iface: Dict[str, Any], di: Dict[str, Any], recon: Dict[str, Any],
               seg: Dict[str, Any], leak_checks: List[Dict[str, Any]], ledger: Dict[str, Any],
               comp: Dict[str, Any], fwd: Dict[str, Any], splits: Dict[str, Any]) -> None:
    """按本次运行结果生成三份 Markdown（不写本地绝对路径以外的推断）。"""
    feat, adj, bench, cal, pit = di["alpha158"], di["adjustment"], di["benchmark"], di["calendar"], di["pit"]

    # ---- 超参接口差异表 ----
    hp_lines = ["| 超参 | 冻结值 | 入口 | 实际生效 | 原样 | 语义等价 | 说明 |", "|---|---|---|---|---|---|---|"]
    for r in iface["rows"]:
        hp_lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            r["hyperparam"], r["frozen_value"], r["entry"], r["effective_value"],
            "是" if r["passed_as_is"] else "**否**", "是" if r["semantic_equal"] else "**否**", r["note"]))
    # ---- 覆盖率表 ----
    cov_lines = ["| 年 | 成分日样本 | 平均覆盖 | 最低列覆盖 | 最低列 | <0.95 列数 | 整行完整率 |", "|---|---|---|---|---|---|---|"]
    for y, v in feat["per_year"].items():
        cov_lines.append("| %s | %d | %.4f | %.4f | %s | %d | %.4f |" % (
            y, v["member_days"], v["mean_coverage"], v["min_coverage"], v["min_feature"],
            v["n_features_below_0.95"], v["row_complete_ratio"]))
    # ---- 切分 / purge 表（H21）----
    seg_lines = ["| 段 | 信号区间 | 成熟截止 | 成分样本 | 标签缺失 | 有限标签 | purge 日数 | purge 样本 | 保留样本 | 末个保留信号日→退出日 |",
                 "|---|---|---|---|---|---|---|---|---|---|"]
    order = ["train", "validation", "holdout"] + ["oos_train_%d" % y for y in (2023, 2024, 2025, 2026)] + \
            ["oos_eval_%d" % y for y in (2023, 2024, 2025, 2026)]
    for k in order:
        s = seg["%s_H21" % k]
        seg_lines.append("| %s | %s ~ %s | %s | %d | %d | %d | %d | %d | %d | %s → %s |" % (
            k, s["segment"][0], s["segment"][1], s["maturity_cutoff"], s["n_member_samples"],
            s["n_label_nan_member"], s["n_label_finite"], s["n_purged_days"], s["n_purged_finite_samples"],
            s["n_kept_finite_samples"], s["last_kept_signal_date"], s["last_kept_exit_date"]))
    aux_lines = ["| 段 | H10 purge 样本 / 保留 | H42 purge 样本 / 保留 |", "|---|---|---|"]
    for k in order:
        a, b = seg["%s_H10" % k], seg["%s_H42" % k]
        aux_lines.append("| %s | %d / %d | %d / %d |" % (k, a["n_purged_finite_samples"], a["n_kept_finite_samples"],
                                                         b["n_purged_finite_samples"], b["n_kept_finite_samples"]))
    gate_keys = ["interface_gate", "pit_gate", "feature_coverage_gate", "adjustment_gate", "label_integrity_gate",
                 "leakage_gate", "split_gate", "ledger_readiness_gate", "comparison_readiness_gate"]
    gate_lines = ["| Gate | 结果 |", "|---|---|"] + ["| %s | %s |" % (k, gate[k]) for k in gate_keys] + \
                 ["| forward_untouched | %s |" % gate["forward_untouched"], "| paper / live | false / false |",
                  "| **p0_verdict** | **%s** |" % gate["p0_verdict"]]

    oos_lines = ["| 模型 | 训练信号区间 | 成熟截止（退出日≤） | 预测区间 | 轮数 |", "|---|---|---|---|---|"]
    for k, v in splits["oos"].items():
        oos_lines.append("| %s | %s ~ %s | %s | %s ~ %s | best_iteration（固定，不早停） |" % (
            k, v["train_start"], v["train_signal_end"], v["maturity_cutoff"], v["predict_start"], v["predict_end"]))

    report = "\n".join([
        "# LightGBM_Model_Research_v1 — P0 Freeze Audit",
        "",
        "> 生成：%s ｜ Phase=P0 ｜ Paper=NO ｜ Live=NO ｜ 未训练 / 未预测 / 未回测 / 未搜参" % gate["generated_at"],
        "",
        "## 1. 结论",
        "",
        "**p0_verdict = %s**" % gate["p0_verdict"],
        "",
        *(["根因："] + ["- " + c for c in gate["fail_root_causes"]] if gate["fail_root_causes"] else ["全部子 Gate PASS。"]),
        "",
        *gate_lines,
        "",
        "## 2. 冻结规格摘要（原样执行）",
        "",
        "- 特征：Qlib Alpha158（%d 列，日频，T Close 可用）；不混 Alpha360/L2Daily/FactorLab；infer_processors=[]，learn_processors=[DropnaLabel]" % feat["n_features"],
        "- 主标签 Y21 = [Open(t+22)/Open(t+1)-1] − 同式 SH000300；辅助 Y10/Y42 同构仅检验；回归",
        "- 成熟：label_availability = 退出日 t+1+H；退出日 > 段截止日 → purge（Train/Valid/Holdout/各 OOS 训练集）",
        "- 切分：IS %s~%s（Train 2017–2020 / Valid 2021 仅早停 / Holdout 2022）；OOS %s~%s，expanding 年度重训" % (IS_START, IS_END, OOS_START, OOS_END),
        "- 超参：loss=mse, lr=0.05, num_leaves=31, max_depth=-1, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=5, lambda_l1=0, lambda_l2=1, min_data_in_leaf=100, max_bin=255, num_boost_round=1000, early_stopping_rounds=100, seed=2026, num_threads=-1",
        "- **早停解释（本 worker 采用，待 ChatGPT 确认）**：Train(2017–2020，退出日≤2020-12-31) + Valid(2021，退出日≤2021-12-31) 跑一次早停得 best_iteration；4 个年度 OOS 模型以该固定轮数重训，不再早停（实现入口：fit(num_boost_round=best_iteration, early_stopping_rounds=0)，lightgbm %s 中 early_stopping(0) → enabled=%s）" % (iface["lightgbm_version"], iface["early_stopping_callback"]["stopping_rounds_0_enabled"]),
        "- 交易（P3）：Top10 等权 / 21 交易日 / T Close→T+1 Open 差额换仓 / lot 100 / 10万+20万 / 佣金 5bp 最低 5 元 / 印花税 2023-08-28 前 1‰ 后 0.5‰（卖）/ 滑点 0（COST_V1）",
        "- 协议 §9 有限修订只记在本包 config/protocol.json（LightGBM 仅作独立模型路线；禁止批量挖因子、禁止按 OOS 调整），SSOT 未改",
        "",
        "## 3. 接口审计（LGBModel 15 项超参）",
        "",
        "lightgbm %s ｜ 平台 %s ｜ 原样传入 %d/%d ｜ 阻塞差异：%s" % (
            iface["lightgbm_version"], iface["platform"], iface["n_passed_as_is"], iface["n_hyperparams"],
            ", ".join(iface["blocking_diffs"]) or "无"),
        "",
        *hp_lines,
        "",
        "附注：LGBModel 额外注入 verbosity=-1（非超参）；fit 内 valid_sets=[train, valid]，lightgbm 4.x 早停跳过训练集只看 valid l2；fit 调 R.log_metrics 需 R.start() 上下文。",
        "",
        "## 4. 数据审计（Gate 0）",
        "",
        "- 日历：数据末日 %s；冻结边界日全为交易日=%s；OOS 末日 %s 之后另有 %d 个交易日（不用于本包）" % (
            cal["data_end"], cal["all_boundaries_present"], OOS_END, cal["trading_days_after_oos_end"]),
        "- PIT：%d 个交易日，每日成分数 %d~%d，窗口内出现过 %d 只成分股，成分日样本 %d" % (
            pit["n_days"], pit["daily_count_min"], pit["daily_count_max"], pit["n_unique_members_in_window"], pit["member_days_total"]),
        "- Alpha158：无负向 Ref（无未来函数）；与 qlib_bridge 配置一致=%s；inf=%d；成分日无任何特征行=%d" % (
            feat["same_as_qlib_bridge_ALPHA158_CONF"], feat["n_inf_values"], feat["member_days_without_any_feature"]),
        "",
        *cov_lines,
        "",
        "- 复权：raw=adj/factor 落 0.01 价位格 %s（%d 样本，最大偏差 open %s / close %s）；close/adjclose 恒定比例通过率 %s（%d 点）；$change=原始价环比，一致率 %s（%d 点）。首轮误按复权环比核对仅 %s，诊断后按字段实际定义修正（见 data_integrity.md）" % (
            _f(adj["tick_grid_pass_rate"]), adj["tick_grid_samples"], _f(adj["tick_grid_max_open_err"]), _f(adj["tick_grid_max_close_err"]),
            _f(adj["adjclose_ratio_pass_rate"]), adj["adjclose_ratio_checks"], _f(adj["change_consistency_pass_rate"]),
            adj["change_consistency_checks"], _f(adj["first_run_change_as_adj_ret_pass_rate"])),
        "- factor 日间漂移（|Δf|≤1e-3 桶）：p50 %s / p99 %s / max %s —— p50 为后复权价取整噪声，尾部含小额除权；披露不作 Gate" % (
            _f(adj["factor_daily_drift"]["non_event_p50"]), _f(adj["factor_daily_drift"]["non_event_p99"]), _f(adj["factor_daily_drift"]["non_event_max"])),
        "- SH000300：%s~%s 共 %d 日，open 缺失 %d 日；factor 恒定=%s" % (
            bench["window"][0], bench["window"][1], bench["n_days"], bench["open_missing_days"], bench["factor_constant"]),
        "",
        "## 5. 标签完整性",
        "",
        "- 抽样手算对账：%d 个样本（每个 H 30 个有限值 + 10 个 NaN），直接读 .day.bin 原始 open 重算；最大绝对误差 **%s**（阈值 1e-6），NaN 不一致 %d" % (
            recon["n_samples"], _f(recon["max_abs_err"], 3), recon["nan_mismatch"]),
        "- 各 H 最大误差：" + "；".join("H%s=%s" % (h, _f(v["max_abs_err"], 3)) for h, v in recon["per_h"].items()),
        "",
        "### H21 各段样本与 purge",
        "",
        *seg_lines,
        "",
        "### H10 / H42（仅检验）purge",
        "",
        *aux_lines,
        "",
        "## 6. 切分 manifest（OOS）",
        "",
        *oos_lines,
        "",
        "## 7. 账本与对照可用性",
        "",
        "- COST_V1 账本（portfolio_share_ledger）合成调仓测试：印花税切换正确=%s；逐票佣金/印花税可用同一 order_cost 精确派生=%s；失败原因（lot_floor/stuck_buy/sold）正确=%s" % (
            ledger["stamp_switch_ok"], ledger["per_asset_cost_derivable_exactly"], ledger["failure_reasons_ok"]),
        "- 账本输出缺字段：" + ("、".join(ledger["missing_fields_in_ledger_output"]) or "无") + "（P3 包装层派生，不改账本核心）",
        *["- P3 需处理：" + g for g in ledger["gaps_for_p3"]],
        "- ALSTM 冻结产物：pred_frozen %d 行（%s~%s），ledger %s~%s（窗口 %s），gate=%s" % (
            comp["alstm_meta"]["pred_rows"], comp["alstm_meta"]["pred_date_min"], comp["alstm_meta"]["pred_date_max"],
            comp["alstm_meta"]["ledger_date_min"], comp["alstm_meta"]["ledger_date_max"], comp["alstm_meta"]["ledger_windows"],
            comp["alstm_meta"]["gate_verdict"]),
        *["- " + n for n in comp["alstm_meta"]["notes"]],
        "- MOM12-1：" + comp["mom12_1"]["verdict"],
        "",
        "## 8. Forward 指纹",
        "",
        "- EP_Shadow_Forward_Run_v1 全部 %d 个文件 sha256 前后一致：%s；变更文件：%s" % (
            fwd["n_files"], fwd["forward_untouched"], fwd["changed_files"] or "无"),
        "",
        "## 9. Open questions",
        "",
        *["%d. %s" % (i + 1, q) for i, q in enumerate(gate["open_questions"])],
        "",
        "## 10. 预注册阈值",
        "",
        "```json",
        json.dumps(THRESH, ensure_ascii=False, indent=1),
        "```",
        "",
    ])
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")

    leak = "\n".join([
        "# Leakage Audit（P0 版）— LightGBM_Model_Research_v1",
        "",
        "结论：leakage_gate = **%s**" % gate["leakage_gate"],
        "",
        "## 检查项",
        "",
        "1. 特征未来函数：Alpha158 %d 个表达式中负向 Ref 数量 = %d（只用 ≤t 的 OHLCV/VWAP，T Close 可用）" % (
            feat["n_features"], len(feat["features_with_negative_ref"])),
        "2. 标签成熟：所有段保留样本的最大退出日 ≤ 段截止日 = %s" % all(v["max_kept_exit_le_cutoff"] for v in seg.values()),
        "3. 跨段：每个训练集末个保留样本的退出日 < 下游段首个信号日（H10/H21/H42 × Train→Valid、Valid→Holdout、各 OOS 训练→预测）：",
        "",
        "| 检查 | 训练集末个保留退出日 | 下游首个信号日 | 结果 |",
        "|---|---|---|---|",
        *["| %s | %s | %s | %s |" % (c["check"], c["train_last_kept_exit"], c["downstream_first_signal"], "PASS" if c["pass"] else "FAIL") for c in leak_checks],
        "",
        "4. 标准化泄漏：infer_processors=[]（不做特征拟合标准化）；learn_processors 只有 DropnaLabel → 无 fit_start/fit_end 跨段拟合",
        "5. 早停：Valid 2021 只用于确定 best_iteration；Holdout 2022 与 OOS 不参与早停；OOS 重训不再早停",
        "6. 超参：冻结，P0 未搜参；P1–P3 禁止按 OOS 调整特征/标签/窗口/超参",
        "7. PIT：样本仅取信号日 t 在 CSI300 成分区间内（D.features span 过滤 ＝ load_point_in_time_mask）",
        "",
        "## 残余风险（披露）",
        "",
        "- 复权价来自源后复权价（2 位小数）归一化，factor 日间漂移 p50≈%s（取整噪声）、p99≈%s（尾部含小额除权）；不构成未来信息" % (
            _f(adj["factor_daily_drift"]["non_event_p50"]), _f(adj["factor_daily_drift"]["non_event_p99"])),
        "- 个股复权 open（含分红）对比价格指数 SH000300（不含分红）→ 超额含股息差，是口径偏差，不是泄漏",
        "- CSI300 成分表本身的 PIT 正确性依赖 instruments/csi300.txt（协议 SSOT 指定来源），P0 未与外部成分历史交叉核对",
        "",
    ])
    (OUT / "audit" / "leakage_audit.md").write_text(leak, encoding="utf-8")

    dim = "\n".join([
        "# Data Integrity — LightGBM_Model_Research_v1 P0",
        "",
        "| 子项 | 结果 |",
        "|---|---|",
        "| 日历 | %s（末日 %s） |" % ("PASS" if cal["pass"] else "FAIL", cal["data_end"]),
        "| PIT | %s（每日 %d~%d） |" % ("PASS" if pit["pass"] else "FAIL", pit["daily_count_min"], pit["daily_count_max"]),
        "| Alpha158 覆盖 | %s |" % ("PASS" if feat["pass"] else "FAIL"),
        "| 复权一致性 | %s |" % ("PASS" if adj["pass"] else "FAIL"),
        "| SH000300 | %s |" % ("PASS" if bench["pass"] else "FAIL"),
        "",
        "## 各年交易日数",
        "",
        "| 年 | 交易日 |", "|---|---|",
        *["| %s | %s |" % (y, n) for y, n in cal["trading_days_per_year"].items()],
        "",
        "## Alpha158 覆盖（分母=PIT 成分日）",
        "",
        *cov_lines,
        "",
        "最低年覆盖的 10 列：" + "，".join("%s=%.4f" % (k, v) for k, v in feat["worst10_features_min_year_coverage"].items()),
        "（2017–2018 低覆盖集中在 ROC/STD/BETA 等长窗口列：新纳入或长停牌个股回看窗口不足；LightGBM 原生处理 NaN，不填补）",
        "",
        "## 复权口径",
        "",
        "- 口径：%s" % adj["convention"],
        "- (a) raw=adj/factor 价位格：%d 样本，通过率 %s" % (adj["tick_grid_samples"], _f(adj["tick_grid_pass_rate"])),
        "- (b) close/adjclose 恒定比例：%d 点，通过率 %s" % (adj["adjclose_ratio_checks"], _f(adj["adjclose_ratio_pass_rate"])),
        "- (c) $change：%s；一致率 %s。**首轮**按「复权环比」假设核对仅 %s → 逐股诊断（sh600000/sz000001/sh600519 原始价环比 100%% 在 1e-5 内）后按实际定义核对；复权环比 vs $change 在 1e-5 内比例 %s（差异来自除权日与 factor 取整抖动）" % (
            adj["change_field_definition"], _f(adj["change_consistency_pass_rate"]), _f(adj["first_run_change_as_adj_ret_pass_rate"]),
            _f(adj["adj_ret_vs_change_pass_rate_1e-5"])),
        "- (d) factor 日间漂移：除权事件日 %d；非事件日 p50 %s / p99 %s / max %s" % (
            adj["factor_daily_drift"]["event_days_gt_1e-3"], _f(adj["factor_daily_drift"]["non_event_p50"]),
            _f(adj["factor_daily_drift"]["non_event_p99"]), _f(adj["factor_daily_drift"]["non_event_max"])),
        "- 成分日 open 有限但 factor 无效：%d" % adj["member_days_open_finite_but_factor_bad"],
        "- 标签价格：%s" % adj["label_price_basis"],
        "",
        "## SH000300",
        "",
        "- open 缺失 %d 日（窗口 %s~%s）；factor 相对极差 %s；%s" % (
            bench["open_missing_days"], bench["window"][0], bench["window"][1], _f(bench["factor_rel_range"]), bench["note"]),
        "",
    ])
    (OUT / "evaluation" / "data_integrity.md").write_text(dim, encoding="utf-8")


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main() -> None:
    """P0 审计全流程：指纹前 → 接口 → 数据 → 标签 → 切分 → 账本/对照 → 写盘 → 指纹后 → gate。"""
    for sub in ("config", "audit", "evaluation"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    fp_before = snapshot_forward()
    t0 = datetime.now()

    iface = audit_interface()
    _write_json(OUT / "evaluation" / "interface_audit.json", iface)
    print("[1] interface", iface["interface_gate"], iface["blocking_diffs"], flush=True)

    qb.init_qlib()
    cal = load_calendar()
    cal_txt = [l.strip() for l in (QLIB_DATA / "calendars" / "day.txt").read_text().splitlines() if l.strip()]
    assert len(cal_txt) == len(cal) and pd.Timestamp(cal_txt[-1]) == cal[-1], "日历文件与 D.calendar 不一致"
    cal_a = audit_calendar(cal)
    print("[2] calendar", cal_a["data_end"], cal_a["pass"], flush=True)

    pit = qb.load_point_in_time_mask(MARKET, IS_START, OOS_END)
    pit.index = pd.DatetimeIndex(pit.index)
    pit_a = audit_pit(pit)
    print("[3] pit", pit_a["daily_count_min"], pit_a["daily_count_max"], pit_a["pass"], flush=True)

    feat_a, cov = audit_alpha158(pit)
    cov.to_csv(OUT / "evaluation" / "alpha158_coverage_by_year.csv")
    print("[4] alpha158", {y: round(v["mean_coverage"], 4) for y, v in feat_a["per_year"].items()}, feat_a["pass"], flush=True)

    adj_a = audit_adjustment(pit)
    bench_a = audit_benchmark(cal)
    print("[5] adj", adj_a["pass"], "bench", bench_a["pass"], flush=True)

    labels = compute_labels()
    recon = reconcile_labels(labels, cal_txt, pit)
    print("[6] label recon max err", recon["max_abs_err"], recon["pass"], flush=True)

    splits = build_splits(cal)
    is_ = splits["is"]
    seg: Dict[str, Any] = {}
    for h in LABEL_HORIZONS:
        ex = labels[h]["excess"]
        for name in ("train", "validation", "holdout"):
            s = is_[name]
            seg["%s_H%d" % (name, h)] = segment_stats(ex, pit, cal, h, s["start"], s["end"], s["end"])
        for k, v in splits["oos"].items():
            y = int(k.split("_")[1])
            seg["oos_train_%d_H%d" % (y, h)] = segment_stats(ex, pit, cal, h, v["train_start"], v["train_signal_end"], v["maturity_cutoff"])
            seg["oos_eval_%d_H%d" % (y, h)] = segment_stats(ex, pit, cal, h, v["predict_start"], v["predict_end"], OOS_END)
    pd.DataFrame([{"key": k, **{kk: vv for kk, vv in v.items() if kk != "segment"},
                   "seg_start": v["segment"][0], "seg_end": v["segment"][1]} for k, v in seg.items()]
                 ).to_csv(OUT / "evaluation" / "purge_stats.csv", index=False)

    # 泄漏检查：每个训练集保留样本的最大退出日 < 下游段首个信号日
    leak_checks = []
    def _chk(name: str, train_key: str, next_start: str) -> None:
        st = seg[train_key]
        ok = st["last_kept_exit_date"] is not None and pd.Timestamp(st["last_kept_exit_date"]) < pd.Timestamp(next_start)
        leak_checks.append({"check": name, "train_last_kept_exit": st["last_kept_exit_date"],
                            "downstream_first_signal": next_start, "pass": bool(ok)})
    for h in LABEL_HORIZONS:
        _chk("train→validation H%d" % h, "train_H%d" % h, is_["validation"]["start"])
        _chk("validation→holdout H%d" % h, "validation_H%d" % h, is_["holdout"]["start"])
        for k, v in splits["oos"].items():
            y = int(k.split("_")[1])
            _chk("%s train→predict H%d" % (k, h), "oos_train_%d_H%d" % (y, h), v["predict_start"])
    all_kept_le_cut = all(v["max_kept_exit_le_cutoff"] for v in seg.values())
    leak_ok = (all(c["pass"] for c in leak_checks) and all_kept_le_cut
               and not feat_a["features_with_negative_ref"])

    # 标签完整性报告
    label_report = {
        "package": PACKAGE, "phase": PHASE,
        "definition": {"Y%d" % h: label_expr(h) + " − 同式(SH000300)" for h in LABEL_HORIZONS},
        "panel_stats": {
            "H%d" % h: {
                "n_member_finite": _member_finite(labels[h]["excess"], pit),
                "mean": float(np.nanmean(labels[h]["excess"].to_numpy(dtype=float))),
                "std": float(np.nanstd(labels[h]["excess"].to_numpy(dtype=float))),
                "bench_nan_days": int(labels[h]["bench"].isna().sum()),
            } for h in LABEL_HORIZONS
        },
        "reconciliation": recon,
        "segments": seg,
        "leakage_checks": leak_checks,
        "pass": bool(recon["pass"]),
    }
    _write_json(OUT / "evaluation" / "label_integrity_report.json", label_report)

    ledger_a = audit_ledger()
    comp_a = audit_comparison()
    _write_json(OUT / "evaluation" / "ledger_readiness.json", ledger_a)
    _write_json(OUT / "evaluation" / "comparison_readiness.json", comp_a)

    feat_fields, feat_names = alpha158_fields()
    write_configs(splits, feat_names, feat_fields)
    write_manifests(splits, seg)
    data_integrity = {"calendar": cal_a, "pit": pit_a, "alpha158": feat_a, "adjustment": adj_a, "benchmark": bench_a}
    _write_json(OUT / "evaluation" / "data_integrity.json", data_integrity)

    fp_after = snapshot_forward()
    changed = sorted(k for k in set(fp_before) | set(fp_after) if fp_before.get(k) != fp_after.get(k))
    fwd = {"n_files": len(fp_before), "changed_files": changed, "forward_untouched": not changed,
           "before": fp_before, "after": fp_after}
    _write_json(OUT / "audit" / "forward_check.json", fwd)

    G = lambda b: "PASS" if b else "FAIL"  # noqa: E731
    gates = {
        "interface_gate": iface["interface_gate"],
        "pit_gate": G(pit_a["pass"] and cal_a["pass"]),
        "feature_coverage_gate": G(feat_a["pass"]),
        "adjustment_gate": G(adj_a["pass"] and bench_a["pass"]),
        "label_integrity_gate": G(recon["pass"]),
        "leakage_gate": G(leak_ok),
        "split_gate": G(cal_a["all_boundaries_present"] and all_kept_le_cut),
        "ledger_readiness_gate": G(ledger_a["pass"]),
        "comparison_readiness_gate": G(comp_a["pass"]),
    }
    root_causes = []
    if gates["interface_gate"] != "PASS":
        root_causes.append("interface_gate=FAIL：num_threads 冻结值 -1 在本地 LGBModel(darwin) 被强制改为 1，无法原样传入，"
                           "且多线程/单线程浮点累加顺序不同不保证逐位等价；按 DoD 不得自行替换，需裁决")
    for k, v in gates.items():
        if v != "PASS" and k != "interface_gate":
            root_causes.append("%s=%s（详见 evaluation/ 对应 json）" % (k, v))
    open_q = [
        "num_threads：冻结 -1，本地 LGBModel 在 macOS 强制 1（libomp SIGSEGV 规避）。是否接受 num_threads=1 作为平台冻结偏差（单线程确定性更强，速度慢）？",
        "早停解释（本 worker 采用）：Train 2017–2020 + Valid 2021 一次早停得 best_iteration，所有年度 OOS 模型固定该轮数、不再早停 —— 待确认",
        "IS Holdout 2022 由早停模型（仅 Train 训练）预测、不重训 —— 待确认",
        "标签处理：冻结为原始 Y21 回归 + DropnaLabel；Qlib Alpha158 默认还有 CSZScoreNorm(label)，本包未采用 —— 待确认",
        "基准口径：个股复权 open 含分红复权，SH000300 为价格指数（本地无全收益指数）→ 超额含股息差，同式同日期但非全收益对全收益",
        "OOS 评估标签：2026 年末段 H21 退出日超过 2026-12-02 的样本不可评估（数量见 purge_stats）；跨年退出允许用于评估",
        "ALSTM 对照：pred 截止 2026-11-11，ledger 为 2017 起连续账本；严格同口径需在 P3 用同一账本回放 pred_frozen（不重训）",
        "MOM12-1：已有 Regime_Strategy_Matrix_v1 日度权益，但 §11 差额换仓/信号相位一致性 P0 不可验证；建议 P3 同账本重算",
    ]
    p0 = "PASS" if all(v == "PASS" for v in gates.values()) and fwd["forward_untouched"] else "FAIL"
    gate = {
        "package": PACKAGE, "phase": PHASE, "generated_at": datetime.now().isoformat(timespec="seconds"),
        **gates,
        "forward_untouched": fwd["forward_untouched"],
        "paper": False, "live": False,
        "p0_verdict": p0,
        "fail_root_causes": root_causes,
        "open_questions": open_q,
        "key_numbers": {
            "data_end": cal_a["data_end"],
            "pit_daily_count_range": [pit_a["daily_count_min"], pit_a["daily_count_max"]],
            "alpha158_mean_coverage_by_year": {y: v["mean_coverage"] for y, v in feat_a["per_year"].items()},
            "label_recon_max_abs_err": recon["max_abs_err"],
            "label_recon_n_samples": recon["n_samples"],
            "hyperparams_passed_as_is": "%d/%d" % (iface["n_passed_as_is"], iface["n_hyperparams"]),
        },
        "no_training": True, "no_prediction": True, "no_param_search": True, "no_backtest": True,
        "artifacts_written": True,
        "runtime_sec": (datetime.now() - t0).total_seconds(),
    }
    _write_json(OUT / "gate.json", gate)
    write_docs(gate, iface, data_integrity, recon, seg, leak_checks, ledger_a, comp_a, fwd, splits)
    # 文档写完后再核一次 Forward 指纹（确保写盘阶段也未触碰 Forward）
    if snapshot_forward() != fp_before:
        raise RuntimeError("Forward 指纹在写文档阶段发生变化")
    print(json.dumps(gates, ensure_ascii=False), "p0_verdict", p0, "forward_untouched", fwd["forward_untouched"])


if __name__ == "__main__":
    main()
