#!/usr/bin/env python3
"""冻结验证的异常检测。

只根据已有的 pred、label、日度 IC 和持仓打标记。
不删除、不修正、不回写 mlruns，也不把模型表现差写成数据错误。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

# 研究 OOS 是交易研究口径，不等于 recorder 里的 Qlib Test。
RESEARCH_OOS_START = "2023-01-01"
RESEARCH_OOS_END = "2026-12-31"
_INSTRUMENT_OK = r"^(SH|SZ|BJ)\d{6}$"
_SEVERITY_RANK = {"ERROR": 0, "WARNING": 1, "INFO": 2, "PASS": 3}
_CATEGORY_NAME = {
    "data": "原始数据",
    "value": "预测与标签",
    "performance": "模型表现",
    "holdings": "持仓",
    "split": "切分口径",
    "decoupling": "收益与信号",
}

# 阈值写进 anomaly_rules.json。依赖 TopK / horizon 的项在 resolve_thresholds 里按 Run 覆盖。
RULES: Dict[str, Any] = {
    "robust_z": "0.6745 * (x - median) / scale。scale 优先用 MAD；MAD 为 0 时改用 IQR，并在记录里写明方法。",
    "robust_z_bands": {"pass": "<3", "info": "[3,4)", "warning": "[4,6)", "extreme": ">=6"},
    "low_signal_abs_ic": 0.01,
    "monthly_outlier_ic": -0.03,
    "monthly_spike_ic": 0.10,
    "low_sample_month_days": 15,
    "low_sample_year_ratio": 0.90,
    "ic_streak_info_days": 10,
    "ic_streak_warning_days": 20,
    "ic_near_zero_abs": 0.005,
    "ic_near_zero_window": 63,
    "ic_history_min_days": 42,
    "ic_history_window": 126,
    "ic_history_min_window": 63,
    "ic_rank_divergence_abs": 0.01,
    "coverage_warning_abs_z": 4.0,
    # 下面两项是默认占位；有 TopK 时按 2/topk、3/topk 覆盖
    "concentration_mult_warn": 2.0,
    "concentration_mult_high": 3.0,
    "industry_concentration": 0.40,
    "cost_burden_annual": 0.06,
    "annualization_days": 238,
    "long_hold_days": 120,
    "label_tail_share": 0.80,
    "default_label_horizon": 2,
    "monotonicity_min_spread": 5e-4,
    "decoupling_multiple": 3.0,
    "decoupling_eps": 1e-4,
    "strong_ic_mult": 3.0,
    "benchmark_abs_annual": 0.30,
    "extreme_persist_days": 5,
    "industry_sources": [
        "console/data/ref/csi300_sw_l1_industry_intervals.parquet",
        "console/data/ref/sw_l1_industry_intervals.parquet",
    ],
    "notes": [
        "阈值按本 Run 的 TopK / label horizon / 日频 PortAna 自适应；换策略须重跑验证。",
        "不规定预测分数必须落在 -1 到 1。",
        "不在未知标签定义时给收益设固定上下限。",
        "年化和月度 IC 的标记是模型表现，不是已确认的数据错误。",
        "收益-信号脱节是泄漏待查标记，不是交易资格结论。",
        "持仓集中只是风险提示，不是策略资格 Gate。",
        "持股天数长不能当成卖不出去。",
    ],
}


def parse_label_horizon(label_expr: Any) -> Tuple[int, bool]:
    """从 label 表达式解析最大前瞻 Ref($close,-N)。解析失败返回默认 horizon。"""
    import re

    text = label_expr if isinstance(label_expr, str) else json.dumps(label_expr, ensure_ascii=False)
    found = [int(item) for item in re.findall(r"Ref\(\s*\$close\s*,\s*-(\d+)\s*\)", text, flags=re.I)]
    if not found:
        return int(RULES["default_label_horizon"]), False
    return max(found), True


def resolve_strategy_context(
    *,
    config: Optional[Dict[str, Any]] = None,
    holdings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """从 recorder config 抽出 TopK 和 label horizon；缺失时用持仓均值回退。"""
    topk = None
    label_expr = None
    source = "missing"
    if isinstance(config, dict):
        strategy = ((config.get("port_analysis_config") or {}).get("strategy") or {})
        kwargs = strategy.get("kwargs") if isinstance(strategy, dict) else {}
        if isinstance(kwargs, dict) and kwargs.get("topk") is not None:
            try:
                topk = int(kwargs["topk"])
                source = "config.port_analysis_config.strategy.kwargs.topk"
            except (TypeError, ValueError):
                topk = None
        label_expr = (config.get("data_handler_config") or {}).get("label")
        if label_expr is None:
            try:
                label_expr = (
                    ((config.get("task") or {}).get("dataset") or {})
                    .get("kwargs", {})
                    .get("handler", {})
                    .get("kwargs", {})
                    .get("label")
                )
            except AttributeError:
                label_expr = None
    if topk is None:
        avg_hold = _num(((holdings or {}).get("summary") or {}).get("avg_n_hold"))
        if avg_hold is not None and avg_hold > 0:
            topk = max(1, int(round(avg_hold)))
            source = "holdings.avg_n_hold"
    horizon, horizon_ok = parse_label_horizon(label_expr)
    return {
        "topk": topk,
        "topk_source": source,
        "label_expr": label_expr,
        "label_horizon": horizon,
        "label_horizon_parsed": horizon_ok,
        "label_tail_dates": max(int(horizon), 1) + 1,
    }


def resolve_thresholds(context: Dict[str, Any]) -> Dict[str, Any]:
    """把基础 RULES 和本 Run 上下文合成实际阈值，写入 anomaly_rules.json。"""
    resolved = dict(RULES)
    topk = context.get("topk")
    if topk:
        resolved["concentration_warning"] = float(RULES["concentration_mult_warn"]) / float(topk)
        resolved["high_concentration"] = float(RULES["concentration_mult_high"]) / float(topk)
        resolved["topk"] = int(topk)
    else:
        # 没有 TopK 时不假装有固定 20%/30% 的策略无关阈值
        resolved["concentration_warning"] = None
        resolved["high_concentration"] = None
        resolved["topk"] = None
    resolved["label_horizon"] = int(context.get("label_horizon") or RULES["default_label_horizon"])
    resolved["label_tail_dates"] = int(context.get("label_tail_dates") or (resolved["label_horizon"] + 1))
    resolved["profile"] = (
        f"阈值按本 Run 自适应：TopK={resolved['topk']}（{context.get('topk_source')}），"
        f"label_horizon={resolved['label_horizon']}，尾窗={resolved['label_tail_dates']} 日，"
        f"年化成本阈值={RULES['cost_burden_annual']}，年样本比例={RULES['low_sample_year_ratio']}。"
        "换策略须重跑验证。"
    )
    return resolved


def pick_industry_path(preferred: Optional[Path], examples_root: Path) -> Optional[Path]:
    """按清单挑第一个可读的行业映射。"""
    candidates: List[Path] = []
    if preferred is not None:
        candidates.append(Path(preferred))
    for rel in RULES.get("industry_sources") or []:
        candidates.append(examples_root / rel)
    seen = set()
    for path in candidates:
        key = str(path.resolve()) if path.exists() else str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_file():
            return path
    return None


def _num(value: Any) -> Optional[float]:
    """有限浮点；无效值写成 None。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number


def _sha256(path: Path) -> Optional[str]:
    """流式哈希，用来确认源文件没有被这次检测改写。"""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_map(paths: Dict[str, Optional[Path]]) -> Dict[str, Optional[str]]:
    """对一组源文件取 sha256。缺失文件记为 None。"""
    out: Dict[str, Optional[str]] = {}
    for name, path in paths.items():
        out[name] = _sha256(path) if path is not None else None
    return out


def _dates_of(index: pd.Index) -> pd.DatetimeIndex:
    """MultiIndex 的日期层，统一成无时区的日。"""
    dates = pd.to_datetime(index.get_level_values(0))
    if getattr(dates, "tz", None) is not None:
        dates = dates.tz_localize(None)
    return pd.DatetimeIndex(dates).normalize()


def _robust_scale(values: np.ndarray) -> Tuple[float, float, str]:
    """返回中位数、尺度和尺度名称。MAD 为 0 时用 IQR。"""
    clean = values[np.isfinite(values)]
    if clean.size == 0:
        return float("nan"), float("nan"), "NONE"
    median = float(np.median(clean))
    mad = float(np.median(np.abs(clean - median)))
    if mad > 0:
        return median, mad, "MAD"
    q1, q3 = np.quantile(clean, [0.25, 0.75])
    iqr = float(q3 - q1)
    if iqr > 0:
        return median, iqr, "IQR"
    return median, float("nan"), "NONE"


def _robust_z_values(values: np.ndarray, median: float, scale: float) -> np.ndarray:
    """按给定中位数和尺度计算 Robust Z。尺度无效时返回 NaN。"""
    if not np.isfinite(scale) or scale == 0:
        return np.full(values.shape, np.nan)
    return 0.6745 * (values - median) / scale


class _Register:
    """收集标记。编号在收尾时按严重程度编排，避免检测顺序变成编号。"""

    def __init__(self) -> None:
        self.rows: List[Dict[str, Any]] = []

    def add(
        self,
        *,
        flag_code: str,
        category: str,
        severity: str,
        rule: str,
        explanation: str,
        source_artifact: str,
        date: str = "",
        instrument: str = "",
        field: str = "",
        observed_value: Any = None,
        reference_value: Any = None,
        examples: Optional[Sequence[Dict[str, Any]]] = None,
    ) -> None:
        """追加一条标记。不适用的日期或股票留空，不补假数据。"""
        sample = list(examples or [])[:8]
        self.rows.append(
            {
                "flag_code": flag_code,
                "category": category,
                "severity": severity,
                "date": date,
                "instrument": instrument,
                "field": field,
                "observed_value": observed_value,
                "reference_value": reference_value,
                "rule": rule,
                "explanation": explanation,
                "source_artifact": source_artifact,
                "confirmed": False,
                "disposition": "保留原始数据，只标记",
                "examples": sample,
            }
        )


def _reconcile(pred: pd.DataFrame, label: pd.DataFrame) -> Dict[str, Any]:
    """按索引对账。Inf 先视作缺失，避免被算进有效匹配。"""
    score = pred["score"].replace([np.inf, -np.inf], np.nan)
    target = label["label"].replace([np.inf, -np.inf], np.nan)
    both = score.index.intersection(target.index)
    pred_only = score.index.difference(target.index)
    label_only = target.index.difference(score.index)
    joined = pd.DataFrame({"score": score.loc[both], "label": target.loc[both]})
    matched_valid = int((joined["score"].notna() & joined["label"].notna()).sum())
    matched_label_nan = int(joined["label"].isna().sum())
    # 索引对齐但预测为空、标签有值：放进「其余」，保证等式闭合
    other = int((joined["score"].isna() & joined["label"].notna()).sum())
    pred_total = int(len(score))
    label_total = int(len(target))
    pred_sum = matched_valid + matched_label_nan + int(len(pred_only)) + other
    label_sum = matched_valid + matched_label_nan + int(len(label_only)) + other
    return {
        "pred_total": pred_total,
        "label_total": label_total,
        "matched_valid": matched_valid,
        "matched_label_nan": matched_label_nan,
        "pred_only": int(len(pred_only)),
        "label_only": int(len(label_only)),
        "other": other,
        "pred_sum": pred_sum,
        "label_sum": label_sum,
        "pred_balanced": pred_sum == pred_total,
        "label_balanced": label_sum == label_total,
        "formula_pred": "pred 总行数 = 有效匹配 + 匹配但 label 为空 + 仅预测 + 其余",
        "formula_label": "label 总行数 = 有效匹配 + 匹配但 label 为空 + 仅标签 + 其余",
    }


def _label_nan_location(pred: pd.DataFrame, label: pd.DataFrame, tail_dates: int) -> Dict[str, Any]:
    """看标签缺失是堆在样本尾巴，还是散落在更早的日期。尾窗长度由 label horizon 决定。"""
    score = pred["score"]
    target = label["label"].replace([np.inf, -np.inf], np.nan)
    both = score.index.intersection(target.index)
    nan_index = target.loc[both][target.loc[both].isna()].index
    if len(nan_index) == 0:
        return {"n": 0, "internal_n": 0, "tail_share": None, "tail_dates": [], "examples": []}
    all_dates = _dates_of(score.index.union(target.index)).unique().sort_values()
    n_tail = max(1, int(tail_dates))
    tail = set(all_dates[-n_tail:])
    nan_dates = _dates_of(nan_index)
    internal_mask = ~pd.Index(nan_dates).isin(tail)
    internal = int(internal_mask.sum())
    # 样例优先取历史日期上的空标签，方便和样本尾巴区分开
    sample_index = nan_index[internal_mask] if internal else nan_index
    examples = []
    for item in list(sample_index[:8]):
        stamp = item[0] if isinstance(item, tuple) else item
        instrument = item[1] if isinstance(item, tuple) and len(item) > 1 else ""
        examples.append(
            {
                "date": str(pd.Timestamp(stamp).date()),
                "instrument": str(instrument),
                "field": "label",
                "value": None,
            }
        )
    return {
        "n": int(len(nan_index)),
        "internal_n": internal,
        "tail_share": _num(1.0 - internal / len(nan_index)),
        "tail_dates": [str(pd.Timestamp(item).date()) for item in list(all_dates[-n_tail:])],
        "examples": examples,
    }


def _daily_frame(series: pd.Series, prefix: str) -> pd.DataFrame:
    """每个交易日的分布摘要。分位数按日计算，不设绝对上下限。"""
    values = series.replace([np.inf, -np.inf], np.nan)
    grouped = values.groupby(level=0)
    frame = pd.DataFrame(
        {
            f"{prefix}_n": grouped.count(),
            f"{prefix}_min": grouped.min(),
            f"{prefix}_max": grouped.max(),
            f"{prefix}_mean": grouped.mean(),
            f"{prefix}_median": grouped.median(),
            f"{prefix}_std": grouped.std(),
            f"{prefix}_p01": grouped.quantile(0.01),
            f"{prefix}_p05": grouped.quantile(0.05),
            f"{prefix}_p95": grouped.quantile(0.95),
            f"{prefix}_p99": grouped.quantile(0.99),
            f"{prefix}_nunique": grouped.nunique(dropna=True),
            f"{prefix}_nan_ratio": values.isna().groupby(level=0).mean(),
        }
    )
    frame.index = _dates_of(frame.index)
    frame.index.name = "date"
    return frame


def _cross_section_z(series: pd.Series, field: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """日内 Robust Z。只把 |z|>=4 的行留到异常表，|<3 的不进入登记。"""
    values = series.replace([np.inf, -np.inf], np.nan).dropna()
    empty = pd.DataFrame(columns=["date", "instrument", "field", "value", "median", "scale", "method", "robust_z", "severity"])
    ratio = pd.DataFrame(columns=["date", f"{field}_extreme_ratio", f"{field}_warn_ratio", f"{field}_info_ratio", f"{field}_scale_method"])
    if values.empty:
        return empty, ratio
    median = values.groupby(level=0).transform("median")
    mad = (values - median).abs().groupby(level=0).transform("median")
    z = pd.Series(np.nan, index=values.index, dtype=float)
    method = pd.Series("MAD", index=values.index)
    usable = mad > 0
    z.loc[usable] = 0.6745 * (values.loc[usable] - median.loc[usable]) / mad.loc[usable]
    scale = mad.copy()
    # 少数交易日 MAD 为 0，改用该日 IQR，避免整日被当成无法检测
    zero_days = mad.groupby(level=0).first()
    zero_days = zero_days[zero_days <= 0].index
    for day in zero_days:
        member = values.index.get_level_values(0) == day
        chunk = values[member].to_numpy(dtype=float)
        med, iqr, how = _robust_scale(chunk)
        if how != "IQR":
            method.loc[member] = how
            continue
        z.loc[member] = _robust_z_values(chunk, med, iqr)
        scale.loc[member] = iqr
        method.loc[member] = "IQR"
        median.loc[member] = med
    abs_z = z.abs()
    dates = _dates_of(values.index)
    tmp = pd.DataFrame({"abs_z": abs_z.to_numpy(), "method": method.to_numpy()}, index=dates)
    ratio = pd.DataFrame(
        {
            f"{field}_extreme_ratio": tmp["abs_z"].ge(6).groupby(level=0).mean(),
            f"{field}_warn_ratio": tmp["abs_z"].ge(4).groupby(level=0).mean(),
            f"{field}_info_ratio": tmp["abs_z"].ge(3).groupby(level=0).mean(),
        }
    )
    ratio[f"{field}_scale_method"] = tmp.groupby(level=0)["method"].agg(lambda s: s.value_counts().index[0])
    keep = abs_z >= 4
    if not keep.any():
        return empty, ratio
    kept = pd.DataFrame(
        {
            "date": dates[keep.to_numpy()],
            "instrument": values.index.get_level_values(1)[keep.to_numpy()].astype(str),
            "field": field,
            "value": values[keep].to_numpy(dtype=float),
            "median": median[keep].to_numpy(dtype=float),
            "scale": scale[keep].to_numpy(dtype=float),
            "method": method[keep].to_numpy(),
            "robust_z": z[keep].to_numpy(dtype=float),
        }
    )
    kept["severity"] = np.where(kept["robust_z"].abs() >= 6, "WARNING", "WARNING")
    kept.loc[kept["robust_z"].abs() < 6, "severity"] = "WARNING"
    return kept, ratio


def _coverage_flags(counts: pd.Series, register: _Register) -> pd.DataFrame:
    """单日股票数相对全样本中位数。变少只说明待查，不直接判错。"""
    clean = counts.dropna().astype(float)
    frame = clean.to_frame("n")
    frame["coverage_z"] = np.nan
    frame["coverage_method"] = ""
    frame["coverage_flag"] = ""
    if clean.empty:
        return frame
    median, scale, method = _robust_scale(clean.to_numpy())
    z = _robust_z_values(clean.to_numpy(), median, scale)
    frame.loc[clean.index, "coverage_z"] = z
    frame["coverage_method"] = method
    examples = []
    for day, score, count in zip(clean.index, z, clean.to_numpy()):
        abs_score = abs(score) if np.isfinite(score) else 0.0
        if abs_score < RULES["coverage_warning_abs_z"] and not (np.isfinite(median) and count < 0.6 * median):
            continue
        day_text = str(pd.Timestamp(day).date())
        examples.append({"date": day_text, "field": "n_names", "value": float(count), "robust_z": _num(score)})
        frame.loc[day, "coverage_flag"] = "COVERAGE_SHIFT"
    if examples:
        examples.sort(key=lambda item: abs(item.get("robust_z") or 0), reverse=True)
        register.add(
            flag_code="COVERAGE_SHIFT",
            category="data",
            severity="WARNING",
            date=examples[0]["date"],
            field="n_names",
            observed_value=examples[0]["value"],
            reference_value=_num(median),
            rule=f"|RobustZ|>= {RULES['coverage_warning_abs_z']}，或当日数量低于中位数的 60%",
            explanation=(
                f"有 {len(examples)} 个交易日的股票数偏离全样本中位数 {median:.0f}。"
                "可能是股票池、行情缺失或过滤，不能只凭数量少认定文件损坏。"
            ),
            source_artifact="pred.pkl",
            examples=examples[:8],
        )
    else:
        register.add(
            flag_code="COVERAGE_SHIFT",
            category="data",
            severity="PASS",
            field="n_names",
            observed_value=_num(clean.median()),
            reference_value=_num(median),
            rule="单日股票数相对全样本中位数的 Robust Z",
            explanation="没有交易日达到覆盖偏离阈值。",
            source_artifact="pred.pkl",
        )
    return frame


def _ic_anomaly(ic_df: pd.DataFrame, register: _Register) -> pd.DataFrame:
    """用过去窗口判断当日 IC，避免当天自己把尺度撑大。"""
    if ic_df.empty:
        return pd.DataFrame(columns=["date", "ic", "rank_ic", "ic_z", "method", "flag"])
    frame = ic_df.sort_values("date").copy()
    ic = frame["ic"].to_numpy(dtype=float)
    ric = frame["rank_ic"].to_numpy(dtype=float)
    z_values = np.full(len(frame), np.nan)
    methods = np.array([""] * len(frame), dtype=object)
    flags = np.array([""] * len(frame), dtype=object)
    window = int(RULES["ic_history_window"])
    min_hist = int(RULES["ic_history_min_days"])
    for pos in range(len(frame)):
        start = max(0, pos - window)
        history = ic[start:pos]
        history = history[np.isfinite(history)]
        # 满 42 个有效日就开始判断；窗口最多 126，不足 126 时用已经积累的历史
        if history.size < min_hist:
            continue
        median, scale, method = _robust_scale(history)
        methods[pos] = method
        if not np.isfinite(ic[pos]):
            continue
        z_values[pos] = float(_robust_z_values(np.array([ic[pos]]), median, scale)[0])
    frame["ic_z"] = z_values
    frame["ic_method"] = methods
    # 连续负 IC：日度 IC 有自相关，10 日只作 INFO，20 日才升 WARNING
    streak = 0
    streak_start = None
    negative_runs: List[Tuple[int, int, int]] = []
    info_days = int(RULES["ic_streak_info_days"])
    warn_days = int(RULES["ic_streak_warning_days"])
    for pos, value in enumerate(ic):
        if np.isfinite(value) and value < 0:
            if streak == 0:
                streak_start = pos
            streak += 1
        else:
            if streak >= info_days and streak_start is not None:
                negative_runs.append((streak_start, pos - 1, streak))
            streak = 0
            streak_start = None
    if streak >= info_days and streak_start is not None:
        negative_runs.append((streak_start, len(ic) - 1, streak))
    for start, end, length in negative_runs:
        flags[start : end + 1] = "IC_NEGATIVE_STREAK"
        severity = "WARNING" if length >= warn_days else "INFO"
        register.add(
            flag_code="IC_NEGATIVE_STREAK",
            category="performance",
            severity=severity,
            date=f"{pd.Timestamp(frame.iloc[start]['date']).date()}~{pd.Timestamp(frame.iloc[end]['date']).date()}",
            field="ic",
            observed_value=length,
            reference_value={"info": info_days, "warning": warn_days},
            rule=f"连续 IC<0：>={info_days} 日 INFO，>={warn_days} 日 WARNING",
            explanation="连续负 IC 更像风格失配或信号偏弱，不是原始数据错误。",
            source_artifact="pred.pkl+label.pkl",
        )
    divergence = []
    limit = float(RULES["ic_rank_divergence_abs"])
    for pos in range(len(frame)):
        if not (np.isfinite(ic[pos]) and np.isfinite(ric[pos])):
            continue
        if abs(ic[pos]) > limit and abs(ric[pos]) > limit and np.sign(ic[pos]) != np.sign(ric[pos]):
            divergence.append(pos)
            if flags[pos]:
                flags[pos] = flags[pos] + "|IC_RANK_DIVERGENCE"
            else:
                flags[pos] = "IC_RANK_DIVERGENCE"
    if divergence:
        examples = [
            {
                "date": str(pd.Timestamp(frame.iloc[pos]["date"]).date()),
                "field": "ic",
                "value": _num(ic[pos]),
                "rank_ic": _num(ric[pos]),
            }
            for pos in divergence[:8]
        ]
        register.add(
            flag_code="IC_RANK_DIVERGENCE",
            category="performance",
            severity="WARNING",
            date=examples[0]["date"],
            field="ic",
            observed_value=len(divergence),
            reference_value=limit,
            rule=f"IC 与 Rank IC 符号相反，且两边绝对值都大于 {limit}",
            explanation="排序相关和线性相关方向不一致，需要看是极端个股还是普遍背离。",
            source_artifact="pred.pkl+label.pkl",
            examples=examples,
        )
    finite_z = np.where(np.isfinite(z_values), np.abs(z_values), -1)
    extreme_pos = np.argsort(-finite_z)[:20]
    extreme_examples = []
    for pos in extreme_pos:
        if finite_z[pos] < 4:
            continue
        code = "IC_EXTREME_NEGATIVE" if ic[pos] < 0 else "IC_EXTREME_POSITIVE"
        flags[pos] = (flags[pos] + "|" if flags[pos] else "") + code
        extreme_examples.append(
            {
                "date": str(pd.Timestamp(frame.iloc[pos]["date"]).date()),
                "field": "ic",
                "value": _num(ic[pos]),
                "robust_z": _num(z_values[pos]),
            }
        )
    if extreme_examples:
        register.add(
            flag_code="IC_EXTREME",
            category="performance",
            severity="WARNING",
            date=extreme_examples[0]["date"],
            field="ic",
            observed_value=extreme_examples[0]["value"],
            reference_value=extreme_examples[0]["robust_z"],
            rule="相对过去最多 126 个交易日（至少 42 日）的中位数和 MAD，|RobustZ|>=4",
            explanation="日度 IC 相对自身近期水平突然变大或变小。这是表现波动，不是数据错误结论。",
            source_artifact="pred.pkl+label.pkl",
            examples=extreme_examples[:8],
        )
    rolled = pd.Series(ic).rolling(int(RULES["ic_near_zero_window"]), min_periods=int(RULES["ic_near_zero_window"])).mean()
    near = rolled.abs() < float(RULES["ic_near_zero_abs"])
    if bool(near.fillna(False).any()):
        register.add(
            flag_code="IC_NEAR_ZERO",
            category="performance",
            severity="INFO",
            field="ic",
            observed_value=int(near.fillna(False).sum()),
            reference_value=RULES["ic_near_zero_abs"],
            rule=f"滚动 {RULES['ic_near_zero_window']} 日 IC 均值的绝对值低于 {RULES['ic_near_zero_abs']}",
            explanation="有一段时间预测和标签几乎对不上。这只说明信号弱，不说明行情文件损坏。",
            source_artifact="pred.pkl+label.pkl",
        )
    frame["flag"] = flags
    return frame


def _slice_ic(ic_df: pd.DataFrame, start: Optional[str], end: Optional[str]) -> Dict[str, Any]:
    """一个日期窗口上的 IC 摘要。窗口外没有数据时天数记 0。"""
    if ic_df.empty or not start or not end:
        return {"start": start, "end": end, "actual_start": None, "actual_end": None, "n_days": 0, "ic_mean": None, "rank_ic_mean": None}
    dates = pd.to_datetime(ic_df["date"])
    mask = (dates >= pd.Timestamp(start)) & (dates <= pd.Timestamp(end))
    part = ic_df.loc[mask.to_numpy()]
    ic = part["ic"].dropna() if not part.empty else pd.Series(dtype=float)
    ric = part["rank_ic"].dropna() if not part.empty else pd.Series(dtype=float)
    actual_start = str(pd.Timestamp(part["date"].min()).date()) if not part.empty else None
    actual_end = str(pd.Timestamp(part["date"].max()).date()) if not part.empty else None
    return {
        "start": start,
        "end": end,
        "actual_start": actual_start,
        "actual_end": actual_end,
        "n_days": int(ic.shape[0]),
        "ic_mean": _num(ic.mean()) if not ic.empty else None,
        "rank_ic_mean": _num(ric.mean()) if not ric.empty else None,
    }


def _year_expected_days(pred: Optional[pd.DataFrame], year: int) -> Optional[int]:
    """该年在对齐样本里实际出现的唯一交易日数，用作当年日历预期。"""
    if pred is None or pred.empty:
        return None
    dates = _dates_of(pred.index)
    mask = dates.year == int(year)
    if not mask.any():
        return None
    return int(pd.DatetimeIndex(dates[mask]).nunique())


def _period_flags(
    prediction: Dict[str, Any],
    ranking: Dict[str, Any],
    register: _Register,
    *,
    pred: Optional[pd.DataFrame] = None,
    thresholds: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, List[Dict[str, str]]], Dict[str, List[Dict[str, str]]]]:
    """年、月表现标记。这些 code 都属于模型表现，不写成 DATA_ERROR。"""
    thr = thresholds or RULES
    by_year_rank = {int(block["year"]): block for block in ranking.get("quantile_by_year") or []}
    yearly_flags: Dict[str, List[Dict[str, str]]] = {}
    mono_fail_years: List[Dict[str, Any]] = []
    for row in prediction.get("yearly") or []:
        year = str(row.get("year"))
        year_int = int(row.get("year"))
        marks: List[Dict[str, str]] = []
        ic_mean = _num(row.get("ic_mean"))
        ric_mean = _num(row.get("rank_ic_mean"))
        n_days = int(row.get("n_days") or 0)
        expected = _year_expected_days(pred, year_int)
        ratio = float(thr.get("low_sample_year_ratio") or RULES["low_sample_year_ratio"])
        if expected and n_days and n_days < ratio * expected:
            marks.append({"code": "LOW_SAMPLE", "severity": "INFO"})
            register.add(
                flag_code="LOW_SAMPLE",
                category="performance",
                severity="INFO",
                date=year,
                field="n_days",
                observed_value=n_days,
                reference_value={"expected_days": expected, "ratio": ratio},
                rule=f"该年有效 IC 天数 < {ratio:.0%} × 样本内该年交易日数",
                explanation="不满当年样本日历仍可能被年化外推。数字可以看，不能当成完整年度。",
                source_artifact="pred.pkl+label.pkl",
            )
        if ic_mean is not None and ic_mean < 0:
            marks.append({"code": "IC_REVERSAL", "severity": "WARNING"})
            register.add(
                flag_code="IC_REVERSAL",
                category="performance",
                severity="WARNING",
                date=year,
                field="ic",
                observed_value=ic_mean,
                reference_value=0,
                rule="年度 IC < 0",
                explanation="该年预测方向整体为负。这是表现异常，不是数据错误。",
                source_artifact="pred.pkl+label.pkl",
            )
        elif ic_mean is not None and abs(ic_mean) < float(thr["low_signal_abs_ic"]):
            marks.append({"code": "LOW_SIGNAL", "severity": "WARNING"})
            register.add(
                flag_code="LOW_SIGNAL",
                category="performance",
                severity="WARNING",
                date=year,
                field="ic",
                observed_value=ic_mean,
                reference_value=thr["low_signal_abs_ic"],
                rule=f"年度 IC 绝对值 < {thr['low_signal_abs_ic']}",
                explanation="该年预测和未来收益几乎无线性关系。不代表行情缺失。",
                source_artifact="pred.pkl+label.pkl",
            )
        if ric_mean is not None and ric_mean < 0:
            marks.append({"code": "RANK_REVERSAL", "severity": "WARNING"})
            register.add(
                flag_code="RANK_REVERSAL",
                category="performance",
                severity="WARNING",
                date=year,
                field="rank_ic",
                observed_value=ric_mean,
                reference_value=0,
                rule="年度 Rank IC < 0",
                explanation="该年排序方向为负。这是选股排序问题，不是已确认的数据错误。",
                source_artifact="pred.pkl+label.pkl",
            )
        block = by_year_rank.get(year_int)
        means = {item.get("q"): _num(item.get("mean_label")) for item in (block or {}).get("rows") or []}
        q1, q5 = means.get("Q1"), means.get("Q5")
        spread = None if q1 is None or q5 is None else abs(q5 - q1)
        min_spread = float(thr.get("monotonicity_min_spread") or RULES["monotonicity_min_spread"])
        if block is not None and block.get("monotonic") is False:
            # 价差太小的偶然破坏不进页面，避免每年一条 WARNING 造成麻木
            if spread is not None and spread < min_spread:
                pass
            else:
                mono_fail_years.append({"year": year_int, "spread": spread, "q1": q1, "q5": q5})
                marks.append({"code": "MONOTONICITY_FAIL", "severity": "INFO"})
        if q1 is not None and q5 is not None and q1 > q5:
            marks.append({"code": "TOP_BOTTOM_INVERSION", "severity": "WARNING"})
            register.add(
                flag_code="TOP_BOTTOM_INVERSION",
                category="performance",
                severity="WARNING",
                date=year,
                field="quantile",
                observed_value={"Q1": q1, "Q5": q5},
                reference_value="Q5>=Q1",
                rule="Q1 平均标签 > Q5 平均标签",
                explanation="预测分数最低的一组反而优于最高的一组。保留原值，只标记待归因。",
                source_artifact="pred.pkl+label.pkl",
                examples=[{"date": year, "field": "Q1", "value": q1}, {"date": year, "field": "Q5", "value": q5}],
            )
        if marks:
            yearly_flags[year] = marks
    # 单年单调失败只 INFO；连续两年及以上升 WARNING 汇总一条
    mono_fail_years.sort(key=lambda item: item["year"])
    for item in mono_fail_years:
        year = str(item["year"])
        register.add(
            flag_code="MONOTONICITY_FAIL",
            category="performance",
            severity="INFO",
            date=year,
            field="quantile",
            observed_value={"monotonic": False, "spread": item["spread"]},
            reference_value={"min_spread": min_spread},
            rule=f"单年五分组不单调且 |Q5-Q1| >= {min_spread}：INFO；连续≥2 年另升 WARNING",
            explanation="单年偶然破坏单调性很常见。这是模型排序噪声，不是数据错误。",
            source_artifact="pred.pkl+label.pkl",
        )
    consecutive = []
    run: List[Dict[str, Any]] = []
    for item in mono_fail_years:
        if run and item["year"] == run[-1]["year"] + 1:
            run.append(item)
        else:
            if len(run) >= 2:
                consecutive.append(list(run))
            run = [item]
    if len(run) >= 2:
        consecutive.append(run)
    for group in consecutive:
        years = [str(item["year"]) for item in group]
        for year in years:
            marks = yearly_flags.setdefault(year, [])
            for mark in marks:
                if mark["code"] == "MONOTONICITY_FAIL":
                    mark["severity"] = "WARNING"
        register.add(
            flag_code="MONOTONICITY_FAIL",
            category="performance",
            severity="WARNING",
            date="~".join(years),
            field="quantile",
            observed_value={"years": years},
            reference_value=2,
            rule="连续 ≥2 个自然年五分组不单调",
            explanation="连续多年排序不单调，比单年偶然破坏更值得复核。仍是表现问题，不是数据错误。",
            source_artifact="pred.pkl+label.pkl",
            examples=[{"date": str(item["year"]), "field": "spread", "value": item["spread"]} for item in group[:8]],
        )
    monthly_flags: Dict[str, List[Dict[str, str]]] = {}
    for row in prediction.get("monthly") or []:
        month = str(row.get("month"))
        marks = []
        ic_mean = _num(row.get("ic_mean"))
        n_days = int(row.get("n_days") or 0)
        if n_days and n_days < int(thr["low_sample_month_days"]):
            marks.append({"code": "LOW_SAMPLE", "severity": "INFO"})
            register.add(
                flag_code="LOW_SAMPLE",
                category="performance",
                severity="INFO",
                date=month,
                field="n_days",
                observed_value=n_days,
                reference_value=thr["low_sample_month_days"],
                rule=f"该月有效 IC 天数少于 {thr['low_sample_month_days']}",
                explanation="样本太短，单月 IC 容易被几天拉动。",
                source_artifact="pred.pkl+label.pkl",
            )
        if ic_mean is not None and ic_mean < float(thr["monthly_outlier_ic"]):
            marks.append({"code": "MONTHLY_OUTLIER", "severity": "WARNING"})
            register.add(
                flag_code="MONTHLY_OUTLIER",
                category="performance",
                severity="WARNING",
                date=month,
                field="ic",
                observed_value=ic_mean,
                reference_value=thr["monthly_outlier_ic"],
                rule=f"月度 IC < {thr['monthly_outlier_ic']}",
                explanation="该月预测明显偏负。先当表现异常复核，不直接改数据。",
                source_artifact="pred.pkl+label.pkl",
            )
        if ic_mean is not None and ic_mean > float(thr["monthly_spike_ic"]):
            marks.append({"code": "MONTHLY_SPIKE", "severity": "INFO"})
            register.add(
                flag_code="MONTHLY_SPIKE",
                category="performance",
                severity="INFO",
                date=month,
                field="ic",
                observed_value=ic_mean,
                reference_value=thr["monthly_spike_ic"],
                rule=f"月度 IC > {thr['monthly_spike_ic']}",
                explanation="该月 IC 异常地高。若同时天数很少，更不能外推。",
                source_artifact="pred.pkl+label.pkl",
            )
        if marks:
            monthly_flags[month] = marks
    return yearly_flags, monthly_flags


def _holdings_flags(
    holdings: Dict[str, Any],
    holdings_daily: pd.DataFrame,
    positions: Any,
    portana: Dict[str, Any],
    industry_path: Optional[Path],
    register: _Register,
    *,
    thresholds: Optional[Dict[str, Any]] = None,
) -> pd.DataFrame:
    """持仓与成本只做风险提示。超过 TopK 的持股数不在这里判错。"""
    thr = thresholds or RULES
    frame = holdings_daily.copy() if isinstance(holdings_daily, pd.DataFrame) else pd.DataFrame()
    if not frame.empty:
        frame["flag"] = ""
        for column, code in (("n_hold", "HOLD_COUNT_SHIFT"), ("turnover", "TURNOVER_SPIKE"), ("cash_ratio", "CASH_SHIFT")):
            if column not in frame.columns:
                continue
            series = frame[column].dropna()
            if series.empty:
                continue
            median, scale, method = _robust_scale(series.to_numpy(dtype=float))
            z = _robust_z_values(series.to_numpy(dtype=float), median, scale)
            # 日期在列里，索引只是行号。用行号做 Timestamp 会变成 1970-01-01。
            date_values = frame.loc[series.index, "date"] if "date" in frame.columns else series.index
            flagged = []
            for day, score, value in zip(date_values, z, series.to_numpy()):
                if not np.isfinite(score) or abs(score) < 4:
                    continue
                day_text = str(pd.Timestamp(day).date())
                flagged.append({"date": day_text, "field": column, "value": _num(value), "robust_z": _num(score), "method": method})
            if flagged:
                frame.loc[series.index[np.abs(z) >= 4], "flag"] = frame.loc[series.index[np.abs(z) >= 4], "flag"].astype(str) + code + ";"
                flagged.sort(key=lambda item: abs(item.get("robust_z") or 0), reverse=True)
                register.add(
                    flag_code=code,
                    category="holdings",
                    severity="WARNING",
                    date=flagged[0]["date"],
                    field=column,
                    observed_value=flagged[0]["value"],
                    reference_value=_num(median),
                    rule=f"{column} 相对全样本的 |RobustZ|>=4（尺度 {method}）",
                    explanation="这是持仓行为相对自身历史的跳动，不是成交失败的证明。",
                    source_artifact="positions_normal",
                    examples=sorted(flagged, key=lambda item: abs(item.get("robust_z") or 0), reverse=True)[:8],
                )
    summary = holdings.get("summary") or {}
    max_weight = _num(summary.get("avg_max_weight"))
    warn_th = thr.get("concentration_warning")
    high_th = thr.get("high_concentration")
    topk = thr.get("topk")
    if max_weight is not None and warn_th is None:
        register.add(
            flag_code="STRATEGY_CONTEXT_UNVERIFIED",
            category="holdings",
            severity="INFO",
            field="avg_max_weight",
            observed_value=max_weight,
            rule="集中度阈值需要 TopK；本 Run 读不到 TopK，跳过自适应阈值",
            explanation="平均最大权重已观测，但没有 TopK 就无法判断是否偏离等权结构。",
            source_artifact="positions_normal",
        )
    elif max_weight is not None:
        if high_th is not None and max_weight > float(high_th):
            code, severity, ref = "HIGH_CONCENTRATION", "WARNING", high_th
        elif warn_th is not None and max_weight > float(warn_th):
            code, severity, ref = "CONCENTRATION_WARNING", "WARNING", warn_th
        else:
            code, severity, ref = "CONCENTRATION_WARNING", "PASS", warn_th
        register.add(
            flag_code=code,
            category="holdings",
            severity=severity,
            field="avg_max_weight",
            observed_value=max_weight,
            reference_value=ref,
            rule=f"平均最大单股权重 > {thr.get('concentration_mult_warn')} / TopK 为 WARNING，> {thr.get('concentration_mult_high')} / TopK 为 HIGH（TopK={topk}）",
            explanation="原策略未必等权。这是集中风险提示，不是持仓文件错误，也不是交易资格结论。",
            source_artifact="positions_normal",
        )
    cum_cost = _num(portana.get("cum_cost"))
    n_days = int(portana.get("n_days") or 0)
    ann_days = float(thr.get("annualization_days") or RULES["annualization_days"])
    cost_limit = float(thr.get("cost_burden_annual") or RULES["cost_burden_annual"])
    if cum_cost is not None and n_days > 0:
        annual_cost = cum_cost / n_days * ann_days
        severity = "WARNING" if annual_cost >= cost_limit else "PASS"
        register.add(
            flag_code="COST_BURDEN",
            category="holdings",
            severity=severity,
            field="annualized_cost",
            observed_value={"annualized_cost": annual_cost, "cum_cost": cum_cost, "n_days": n_days},
            reference_value=cost_limit,
            rule=f"年化成本 = cum_cost / n_days × {int(ann_days)} >= {cost_limit}",
            explanation="用年化成本比较不同回测长度。累计成本只作观测。这不是数据损坏结论。",
            source_artifact=str(portana.get("report_file") or "report_normal"),
        )
    _long_hold_flag(positions, register)
    _industry_flag(positions, industry_path, register)
    return frame


def _long_hold_flag(positions: Any, register: _Register) -> None:
    """最长持有天数只作观察。不能从 count_day 推出卖单失败。"""
    if not isinstance(positions, dict):
        return
    longest = 0
    instrument = ""
    day_text = ""
    for day, pos in positions.items():
        basket = getattr(pos, "position", None)
        if not isinstance(basket, dict):
            continue
        for code, info in basket.items():
            if not isinstance(info, dict):
                continue
            count = info.get("count_day")
            if count is None:
                continue
            try:
                count = int(count)
            except (TypeError, ValueError):
                continue
            if count > longest:
                longest = count
                instrument = str(code)
                day_text = str(pd.Timestamp(day).date())
    if longest <= 0:
        return
    severity = "INFO" if longest >= int(RULES["long_hold_days"]) else "PASS"
    register.add(
        flag_code="LONG_HOLD",
        category="holdings",
        severity=severity,
        date=day_text,
        instrument=instrument if severity == "INFO" else "",
        field="count_day",
        observed_value=longest,
        reference_value=RULES["long_hold_days"],
        rule=f"单只股票 count_day >= {RULES['long_hold_days']}",
        explanation="持有很久只说明仓位留得长，不能据此认定无法卖出。",
        source_artifact="positions_normal",
    )


def _industry_flag(positions: Any, industry_path: Optional[Path], register: _Register) -> None:
    """有行业区间映射才算集中度。没有映射就明确写成不可验证。"""
    if industry_path is None or not Path(industry_path).is_file():
        register.add(
            flag_code="INDUSTRY_UNVERIFIED",
            category="holdings",
            severity="INFO",
            field="industry_weight",
            rule="仅在申万一级区间映射可读时计算行业集中",
            explanation=f"候选源 {RULES.get('industry_sources')} 都不可读，本项不可验证。",
            source_artifact="positions_normal",
        )
        return
    try:
        table = pd.read_parquet(industry_path)
    except Exception as exc:  # noqa: BLE001 — 映射读失败时保留其余持仓标记
        register.add(
            flag_code="INDUSTRY_UNVERIFIED",
            category="holdings",
            severity="INFO",
            field="industry_weight",
            observed_value=str(exc),
            rule="行业映射需要能读成区间表",
            explanation="行业映射读取失败，本项不可验证。",
            source_artifact="positions_normal",
        )
        return
    required = {"instrument", "industry_code", "start_date", "end_date"}
    if not required.issubset(table.columns) or not isinstance(positions, dict):
        register.add(
            flag_code="INDUSTRY_UNVERIFIED",
            category="holdings",
            severity="INFO",
            field="industry_weight",
            rule="行业映射列不完整或没有持仓",
            explanation="行业集中不可验证。",
            source_artifact="positions_normal",
        )
        return
    intervals: Dict[str, List[Tuple[pd.Timestamp, pd.Timestamp, str]]] = {}
    for row in table.itertuples(index=False):
        inst = str(getattr(row, "instrument")).strip().upper()
        intervals.setdefault(inst, []).append(
            (
                pd.Timestamp(getattr(row, "start_date")).normalize(),
                pd.Timestamp(getattr(row, "end_date")).normalize(),
                str(getattr(row, "industry_code")),
            )
        )
    daily_max = []
    for day, pos in positions.items():
        try:
            weights = pos.get_stock_weight_dict(only_stock=False)
        except Exception:
            continue
        buckets: Dict[str, float] = {}
        mapped = 0.0
        total = 0.0
        when = pd.Timestamp(day).normalize()
        for code, weight in weights.items():
            try:
                value = float(weight)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(value):
                continue
            total += value
            industry = ""
            for start, end, name in intervals.get(str(code).upper(), []):
                if start <= when <= end:
                    industry = name
                    break
            if not industry:
                continue
            mapped += value
            buckets[industry] = buckets.get(industry, 0.0) + value
        if total <= 0 or mapped < 0.5 * total or not buckets:
            continue
        daily_max.append(max(buckets.values()))
    if not daily_max:
        register.add(
            flag_code="INDUSTRY_UNVERIFIED",
            category="holdings",
            severity="INFO",
            field="industry_weight",
            rule="至少一半持仓权重能映射到行业才计算",
            explanation="可映射的持仓权重不足，行业集中不可验证。",
            source_artifact="positions_normal",
        )
        return
    average = float(np.mean(daily_max))
    severity = "WARNING" if average >= float(RULES["industry_concentration"]) else "PASS"
    register.add(
        flag_code="INDUSTRY_CONCENTRATION",
        category="holdings",
        severity=severity,
        field="max_industry_weight",
        observed_value=average,
        reference_value=RULES["industry_concentration"],
        rule=f"可映射持仓里，日最大行业权重的平均值 >= {RULES['industry_concentration']}",
        explanation="行业集中是组合风险提示。映射不到的权重不参与这个最大值。",
        source_artifact="positions_normal",
    )


def _split_compare(
    ic_df: pd.DataFrame,
    test_span: Optional[Tuple[str, str]],
    register: _Register,
) -> Dict[str, Any]:
    """Qlib Test、研究 OOS、去掉最新年并列。三者日期相同才算口径重合。"""
    full = _slice_ic(
        ic_df,
        str(pd.Timestamp(ic_df["date"].min()).date()) if not ic_df.empty else None,
        str(pd.Timestamp(ic_df["date"].max()).date()) if not ic_df.empty else None,
    )
    qlib_test = _slice_ic(ic_df, test_span[0], test_span[1]) if test_span else {
        "start": None, "end": None, "actual_start": None, "actual_end": None, "n_days": 0, "ic_mean": None, "rank_ic_mean": None
    }
    research = _slice_ic(ic_df, RESEARCH_OOS_START, RESEARCH_OOS_END)
    latest_year = int(pd.Timestamp(ic_df["date"].max()).year) if not ic_df.empty else None
    exclude = _slice_ic(
        ic_df,
        full.get("start"),
        f"{latest_year - 1}-12-31" if latest_year else None,
    )
    same = False
    if test_span and full.get("actual_start") and full.get("actual_end"):
        same = full["actual_start"] >= test_span[0] and full["actual_end"] <= test_span[1]
    if same:
        register.add(
            flag_code="SPLIT_AMBIGUITY",
            category="split",
            severity="WARNING",
            date=f"{full.get('actual_start')}~{full.get('actual_end')}",
            field="oos",
            observed_value={"qlib_test": [qlib_test.get("start"), qlib_test.get("end")], "full": [full.get("actual_start"), full.get("actual_end")]},
            reference_value=[RESEARCH_OOS_START, RESEARCH_OOS_END],
            rule="对齐样本的全部日期都落在 Qlib Test 里，因此 Qlib Test 的 IC 会和全样本相同",
            explanation="这不是算错。Qlib Test 不等于研究 OOS（2023—2026）。两个口径必须分开看。",
            source_artifact="recorder params",
        )
    elif test_span is None:
        register.add(
            flag_code="SPLIT_AMBIGUITY",
            category="split",
            severity="INFO",
            field="oos",
            rule="没有读到 Qlib Test 起止日期",
            explanation="官方 Test 不可验证。研究 OOS 仍按 2023-01-01 至 2026-12-31 单独计算。",
            source_artifact="recorder params",
        )
    return {
        "full_sample": full,
        "qlib_test": qlib_test,
        "research_oos": research,
        "exclude_latest_year": exclude,
        "qlib_test_equals_full_sample": same,
        "research_window": [RESEARCH_OOS_START, RESEARCH_OOS_END],
    }


def _integrity_flags(
    pred: pd.DataFrame,
    label: pd.DataFrame,
    recon: Dict[str, Any],
    dup_pred: int,
    dup_label: int,
    register: _Register,
    *,
    thresholds: Optional[Dict[str, Any]] = None,
) -> None:
    """缺失、无穷、重复、代码和未匹配。对账不平才是 ERROR。"""
    thr = thresholds or RULES
    tail_dates = int(thr.get("label_tail_dates") or RULES.get("label_tail_dates") or 3)
    if not (recon["pred_balanced"] and recon["label_balanced"]):
        register.add(
            flag_code="DATA_RECONCILIATION_ERROR",
            category="data",
            severity="ERROR",
            field="index",
            observed_value={"pred_sum": recon["pred_sum"], "pred_total": recon["pred_total"], "label_sum": recon["label_sum"], "label_total": recon["label_total"]},
            rule=recon["formula_pred"],
            explanation="去重后的行数对不上等式。在修好对账之前，不要把这份结果当成完整样本。",
            source_artifact="pred.pkl+label.pkl",
        )
    else:
        register.add(
            flag_code="DATA_RECONCILIATION_ERROR",
            category="data",
            severity="PASS",
            field="index",
            observed_value=recon["pred_total"],
            rule=recon["formula_pred"],
            explanation="pred 与 label 的行数等式闭合。",
            source_artifact="pred.pkl+label.pkl",
        )
    if int(recon.get("other") or 0) > 0:
        register.add(
            flag_code="RECONCILIATION_RESIDUAL",
            category="data",
            severity="WARNING",
            field="other",
            observed_value=recon["other"],
            reference_value=0,
            rule="对账『其余』桶非零：索引对齐但 score 为空且 label 有值",
            explanation="等式可能仍闭合，但『其余』说明有预测空洞。需要单独核查这些行。",
            source_artifact="pred.pkl+label.pkl",
        )
    pred_nan = int(pred["score"].isna().sum())
    label_nan = int(label["label"].replace([np.inf, -np.inf], np.nan).isna().sum())
    pred_inf = int(np.isinf(pd.to_numeric(pred["score"], errors="coerce")).sum())
    label_inf = int(np.isinf(pd.to_numeric(label["label"], errors="coerce")).sum())
    if pred_nan:
        register.add(
            flag_code="PRED_MISSING",
            category="data",
            severity="WARNING",
            field="score",
            observed_value=pred_nan,
            reference_value=recon["pred_total"],
            rule="预测缺失行数非零",
            explanation="预测里有空值。先看是否集中在少数日期，再决定是过滤还是数据缺口。",
            source_artifact="pred.pkl",
        )
    if label_nan:
        location = _label_nan_location(pred, label, tail_dates)
        internal = int(location["internal_n"])
        if internal > 0:
            register.add(
                flag_code="INTERNAL_LABEL_MISSING",
                category="data",
                severity="WARNING",
                field="label",
                observed_value=internal,
                reference_value=location["n"],
                rule=f"标签缺失没有集中在最后 {tail_dates} 个交易日（由 label horizon 决定）",
                explanation="历史日期里也有空标签，需要检查行情缺口或标签计算，不能只当成样本尾巴。",
                source_artifact="label.pkl",
                examples=location.get("examples") or [],
            )
        else:
            register.add(
                flag_code="LABEL_NOT_MATURE",
                category="data",
                severity="INFO",
                field="label",
                observed_value=location["n"],
                reference_value=location["tail_share"],
                rule=f"至少 {float(thr['label_tail_share']):.0%} 的空标签落在最后 {tail_dates} 个交易日",
                explanation="空标签堆在样本末端，更像标签窗口还没走完，不像散落的历史缺口。",
                source_artifact="label.pkl",
            )
    if pred_inf or label_inf:
        register.add(
            flag_code="INFINITE_VALUE",
            category="data",
            severity="WARNING",
            field="score/label",
            observed_value={"pred_inf": pred_inf, "label_inf": label_inf},
            rule="Inf 行数非零（独立于 NaN）",
            explanation="Inf 几乎必然是计算错误（除零、对数等）。NaN 可能只是停牌或新股。保留原值，不回写文件。ERROR 仍只留给对账不平。",
            source_artifact="pred.pkl+label.pkl",
        )
    if dup_pred or dup_label:
        register.add(
            flag_code="DUPLICATE_INDEX",
            category="data",
            severity="WARNING",
            field="index",
            observed_value={"pred": dup_pred, "label": dup_label},
            rule="同一日期和股票出现重复行",
            explanation="对账使用去重后的索引（保留第一条）。重复本身仍然标记。",
            source_artifact="pred.pkl+label.pkl",
        )
    if recon["pred_only"]:
        pred_only_index = pred.index.difference(label.index)
        pred_examples = []
        for item in list(pred_only_index[:8]):
            stamp = item[0] if isinstance(item, tuple) else item
            instrument = item[1] if isinstance(item, tuple) and len(item) > 1 else ""
            pred_examples.append(
                {
                    "date": str(pd.Timestamp(stamp).date()),
                    "instrument": str(instrument),
                    "field": "score",
                    "value": _num(pred["score"].loc[item]) if item in pred.index else None,
                }
            )
        register.add(
            flag_code="UNMATCHED_PRED",
            category="data",
            severity="WARNING",
            field="index",
            observed_value=recon["pred_only"],
            reference_value=recon["pred_total"],
            rule="预测索引在标签中不存在",
            explanation="这些预测没有对应标签，不能进入 IC。先核对是尾部未成熟还是代码对不上。",
            source_artifact="pred.pkl",
            examples=pred_examples,
        )
    if recon["label_only"]:
        register.add(
            flag_code="UNMATCHED_LABEL",
            category="data",
            severity="WARNING",
            field="index",
            observed_value=recon["label_only"],
            reference_value=recon["label_total"],
            rule="标签索引在预测中不存在",
            explanation="有标签没有预测。IC 不会使用这些行。",
            source_artifact="label.pkl",
        )
    codes = pd.Index(pred.index.get_level_values(1)).append(pd.Index(label.index.get_level_values(1))).astype(str).unique()
    bad = [code for code in codes if not __import__("re").match(_INSTRUMENT_OK, code)]
    if bad:
        register.add(
            flag_code="ILLEGAL_INSTRUMENT",
            category="data",
            severity="WARNING",
            field="instrument",
            observed_value=len(bad),
            rule="代码需匹配 SH/SZ/BJ 加 6 位数字",
            explanation="格式不对的代码单独列出。不因为格式异常就删除记录。",
            source_artifact="pred.pkl+label.pkl",
            examples=[{"instrument": code, "field": "instrument"} for code in bad[:8]],
        )


def _counts(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """按类别和等级计数。PASS 也计入，方便和告警对照。"""
    out = {key: {"ERROR": 0, "WARNING": 0, "INFO": 0, "PASS": 0} for key in _CATEGORY_NAME}
    for row in rows:
        category = row.get("category") or "data"
        severity = row.get("severity") or "INFO"
        out.setdefault(category, {"ERROR": 0, "WARNING": 0, "INFO": 0, "PASS": 0})
        if severity not in out[category]:
            out[category][severity] = 0
        out[category][severity] += 1
    return out


def _page_flags(rows: Sequence[Dict[str, Any]], limit: int = 120) -> List[Dict[str, Any]]:
    """页面用的标记。PASS 不进主表，避免把通过项淹没告警。"""
    flagged = [row for row in rows if row.get("severity") != "PASS"]
    flagged.sort(key=lambda row: (_SEVERITY_RANK.get(row.get("severity"), 9), row.get("flag_code") or ""))
    return flagged[:limit]


def _group_counts(rows: Sequence[Dict[str, Any]], key: str, limit: int) -> List[Dict[str, Any]]:
    """按年份、月份或股票汇总非 PASS 标记的条数。"""
    bucket: Dict[str, int] = {}
    for row in rows:
        if row.get("severity") == "PASS":
            continue
        name = str(row.get(key) or "")
        if not name:
            continue
        bucket[name] = bucket.get(name, 0) + 1
    ordered = sorted(bucket.items(), key=lambda item: item[1], reverse=True)[:limit]
    return [{"name": name, "n": count} for name, count in ordered]


def _examples_from_outliers(outliers: pd.DataFrame) -> List[Dict[str, Any]]:
    """极端值样例只取 |z| 最大的几条，完整名单留在 parquet。"""
    if outliers.empty:
        return []
    ordered = outliers.assign(_abs=outliers["robust_z"].abs()).sort_values("_abs", ascending=False).head(8)
    rows = []
    for record in ordered.itertuples(index=False):
        rows.append(
            {
                "date": str(pd.Timestamp(record.date).date()),
                "instrument": record.instrument,
                "field": record.field,
                "value": _num(record.value),
                "robust_z": _num(record.robust_z),
                "method": record.method,
            }
        )
    return rows


def _extreme_rate_stats(outliers: pd.DataFrame, n_trading_days: int) -> Dict[str, Any]:
    """截面极端值的触发率与持续在榜股票，供页面和元规则使用。"""
    if outliers.empty or n_trading_days <= 0:
        return {
            "extreme_days": 0,
            "extreme_rows": 0,
            "warn_per_day": 0.0,
            "persistent_instruments": [],
        }
    by_day = outliers.groupby("date").size()
    persist = int(RULES["extreme_persist_days"])
    instrument_days = outliers.groupby("instrument")["date"].nunique()
    persistent = [
        {"name": str(code), "n": int(count)}
        for code, count in instrument_days[instrument_days >= persist].sort_values(ascending=False).head(20).items()
    ]
    return {
        "extreme_days": int(by_day.shape[0]),
        "extreme_rows": int(len(outliers)),
        "warn_per_day": float(len(outliers) / n_trading_days),
        "daily_counts": by_day.astype(float),
        "persistent_instruments": persistent,
    }


def _extreme_governance(outliers: pd.DataFrame, n_trading_days: int, register: _Register) -> Dict[str, Any]:
    """汇总极端值，并在日触发率相对自身中位数过高时打元规则。"""
    stats = _extreme_rate_stats(outliers, n_trading_days)
    if outliers.empty:
        register.add(
            flag_code="EXTREME_VALUE",
            category="value",
            severity="PASS",
            field="score/label",
            rule="日内 |RobustZ|>=4",
            explanation="没有交易日出现达到阈值的截面极端值。",
            source_artifact="pred.pkl+label.pkl",
        )
        return {key: value for key, value in stats.items() if key != "daily_counts"}
    n_extreme = int((outliers["robust_z"].abs() >= 6).sum())
    register.add(
        flag_code="EXTREME_VALUE",
        category="value",
        severity="WARNING" if n_extreme else "INFO",
        field="score/label",
        observed_value={
            "rows_abs_z_ge_4": int(len(outliers)),
            "rows_abs_z_ge_6": n_extreme,
            "warn_per_day": stats["warn_per_day"],
            "extreme_days": stats["extreme_days"],
        },
        reference_value=4,
        rule="日内 |RobustZ|>=4 记入 parquet；页面只保留一条汇总。3 到 4 只计入日表比例。",
        explanation="极端分数或标签被标记后仍保留。没有把它们从预测文件里删掉。",
        source_artifact="pred.pkl+label.pkl",
        examples=_examples_from_outliers(outliers),
    )
    daily_counts = stats.get("daily_counts")
    if isinstance(daily_counts, pd.Series) and len(daily_counts) >= 20:
        median, scale, method = _robust_scale(daily_counts.to_numpy(dtype=float))
        z = _robust_z_values(np.array([float(daily_counts.mean())]), median, scale)[0]
        if np.isfinite(z) and z >= 4:
            register.add(
                flag_code="EXTREME_RATE_SPIKE",
                category="value",
                severity="WARNING",
                field="warn_per_day",
                observed_value={"mean_per_day": _num(daily_counts.mean()), "median_per_day": _num(median), "robust_z": _num(z)},
                reference_value=4,
                rule=f"日均 |Z|>=4 行数相对样本内日中位数的 RobustZ>={4}（尺度 {method}）",
                explanation="截面极端值触发率异常升高，需要看是否换数据源或计算口径。",
                source_artifact="pred.pkl+label.pkl",
            )
        elif stats["warn_per_day"] > 0:
            register.add(
                flag_code="EXTREME_RATE_SPIKE",
                category="value",
                severity="INFO",
                field="warn_per_day",
                observed_value={"warn_per_day": stats["warn_per_day"], "extreme_days": stats["extreme_days"]},
                reference_value=_num(median) if np.isfinite(median) else None,
                rule="报告截面极端值日均触发率，供告警频率治理",
                explanation="A 股日截面上 |Z|>=4 并不罕见。看触发率走势，而不是每天逐条报警。",
                source_artifact="pred.pkl+label.pkl",
            )
    if stats["persistent_instruments"]:
        register.add(
            flag_code="EXTREME_PERSISTENT_NAME",
            category="value",
            severity="INFO",
            field="instrument",
            observed_value=stats["persistent_instruments"][:5],
            reference_value=RULES["extreme_persist_days"],
            rule=f"同一股票在 >= {RULES['extreme_persist_days']} 个交易日出现 |RobustZ|>=4",
            explanation="持续在榜的股票聚合报告，避免同一票日日占满登记表。",
            source_artifact="pred.pkl+label.pkl",
            examples=[
                {"instrument": item["name"], "field": "n_days", "value": item["n"]}
                for item in stats["persistent_instruments"][:8]
            ],
        )
    return {key: value for key, value in stats.items() if key != "daily_counts"}


def _decoupling_flags(
    prediction: Dict[str, Any],
    portana: Dict[str, Any],
    holdings: Dict[str, Any],
    register: _Register,
    *,
    thresholds: Optional[Dict[str, Any]] = None,
    yearly_flags: Optional[Dict[str, List[Dict[str, str]]]] = None,
) -> None:
    """收益相对 IC 可解释量级是否脱节；并检查基准序列是否异常。"""
    thr = thresholds or RULES
    yearly_flags = yearly_flags if yearly_flags is not None else {}
    by_ic = {int(row["year"]): row for row in prediction.get("yearly") or []}
    topk = thr.get("topk")
    avg_hold = _num(((holdings or {}).get("summary") or {}).get("avg_n_hold"))
    n_names = float(topk or avg_hold or 0)
    ann = float(thr.get("annualization_days") or RULES["annualization_days"])
    multiple = float(thr.get("decoupling_multiple") or RULES["decoupling_multiple"])
    eps = float(thr.get("decoupling_eps") or RULES["decoupling_eps"])
    strong_ic = float(thr["low_signal_abs_ic"]) * float(thr.get("strong_ic_mult") or RULES["strong_ic_mult"])
    bench_limit = float(thr.get("benchmark_abs_annual") or RULES["benchmark_abs_annual"])

    missing_bench = portana.get("status") == "缺失" or not (portana.get("yearly") or [])
    blocks = portana.get("blocks") or {}
    bench_block = blocks.get("benchmark") if isinstance(blocks, dict) else None
    if missing_bench or bench_block is None:
        # 以实际序列为准：没有分年基准就标异常
        if portana.get("status") != "缺失" and bench_block is None:
            register.add(
                flag_code="BENCHMARK_ANOMALY",
                category="decoupling",
                severity="WARNING",
                field="benchmark",
                rule="PortAna report 缺少可读的 benchmark 风险块或日频 bench 序列",
                explanation="基准序列对齐可疑。这不是模型表现差，需要先核对 bench 列。",
                source_artifact=str(portana.get("report_file") or "report_normal"),
            )
    for row in portana.get("yearly") or []:
        year = int(row["year"])
        bench = _num(row.get("annualized_bench"))
        if bench is not None and abs(bench) > bench_limit:
            register.add(
                flag_code="BENCHMARK_ANOMALY",
                category="decoupling",
                severity="WARNING",
                date=str(year),
                field="annualized_bench",
                observed_value=bench,
                reference_value=bench_limit,
                rule=f"基准年化收益绝对值 > {bench_limit}",
                explanation="基准年收益超出常见区间，优先怀疑序列对齐或指数代码，而不是策略本身。",
                source_artifact=str(portana.get("report_file") or "report_normal"),
            )
        ic_row = by_ic.get(year) or {}
        ic_mean = _num(ic_row.get("ic_mean"))
        excess = _num(row.get("annualized_excess_with_cost"))
        sigma = _num(row.get("return_std"))
        if sigma is None:
            sigma = _num(row.get("label_std"))
        if ic_mean is None or excess is None or n_names <= 0:
            continue
        if abs(ic_mean) >= strong_ic:
            continue
        if sigma is None or not np.isfinite(sigma) or sigma <= 0:
            continue
        expected = abs(ic_mean) * sigma * np.sqrt(n_names) * np.sqrt(ann)
        limit = multiple * max(expected, eps)
        if abs(excess) > limit:
            mark = {"code": "RETURN_SIGNAL_DECOUPLING", "severity": "WARNING"}
            yearly_flags.setdefault(str(year), []).append(mark)
            register.add(
                flag_code="RETURN_SIGNAL_DECOUPLING",
                category="decoupling",
                severity="WARNING",
                date=str(year),
                field="annualized_excess_with_cost",
                observed_value={
                    "excess": excess,
                    "ic": ic_mean,
                    "sigma": sigma,
                    "n": n_names,
                    "expected": _num(expected),
                    "limit": _num(limit),
                },
                reference_value={"multiple": multiple, "formula": "|IC|*σ*sqrt(N)*sqrt(238)"},
                rule=f"|年化超额| > {multiple} × max(|IC|·σ·√N·√{int(ann)}, {eps})，且 |IC| < {strong_ic}",
                explanation="组合超额远超当期 IC 可解释量级，疑似收益-信号脱节或泄漏待查。不是已确认数据错误，也不改变交易资格。",
                source_artifact="portana+pred.pkl+label.pkl",
            )


def screen(
    *,
    pred: Optional[pd.DataFrame],
    label: Optional[pd.DataFrame],
    ic_df: pd.DataFrame,
    prediction: Dict[str, Any],
    ranking: Dict[str, Any],
    holdings: Dict[str, Any],
    holdings_daily: pd.DataFrame,
    positions: Any,
    portana: Dict[str, Any],
    test_span: Optional[Tuple[str, str]],
    dup_pred: int,
    dup_label: int,
    industry_path: Optional[Path] = None,
    strategy_context: Optional[Dict[str, Any]] = None,
    thresholds: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """跑完全部检测，返回可写入报告的摘要和明细表。"""
    context = strategy_context or resolve_strategy_context(holdings=holdings)
    thr = thresholds or resolve_thresholds(context)
    register = _Register()
    unverifiable: List[str] = [
        "recorder 未分存 train/valid 日度 IC，过拟合量化不可验证。",
    ]
    if context.get("topk") is None:
        unverifiable.append("未读到 TopK，集中度自适应阈值跳过。")
        register.add(
            flag_code="STRATEGY_CONTEXT_UNVERIFIED",
            category="holdings",
            severity="INFO",
            field="topk",
            rule="TopK 来自 config.port_analysis_config.strategy.kwargs.topk，缺失时用 avg_n_hold",
            explanation="本 Run 没有可用的 TopK，依赖 TopK 的阈值不生效。",
            source_artifact="config",
        )
    if pred is None or label is None or "score" not in getattr(pred, "columns", []) or "label" not in getattr(label, "columns", []):
        register.add(
            flag_code="ANOMALY_SCREEN_INCOMPLETE",
            category="data",
            severity="WARNING",
            field="pred/label",
            rule="核心对账需要 pred.pkl 和 label.pkl",
            explanation="缺少预测或标签，异常检测不完整。持仓规则仍会尽量执行。",
            source_artifact="pred.pkl+label.pkl",
        )
        if holdings:
            _holdings_flags(holdings, holdings_daily, positions, portana, industry_path, register, thresholds=thr)
        packaged = _package(register, unverifiable, "ANOMALY_SCREEN_INCOMPLETE", pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}, {})
        packaged["strategy_context"] = context
        packaged["thresholds"] = thr
        packaged["rules_profile"] = thr.get("profile")
        return packaged
    recon = _reconcile(pred, label)
    _integrity_flags(pred, label, recon, dup_pred, dup_label, register, thresholds=thr)
    print("anomaly: daily distributions", flush=True)
    score_daily = _daily_frame(pred["score"], "pred")
    label_daily = _daily_frame(label["label"], "label")
    coverage = _coverage_flags(score_daily["pred_n"], register)
    print("anomaly: cross section", flush=True)
    pred_out, pred_ratio = _cross_section_z(pred["score"], "pred")
    label_out, label_ratio = _cross_section_z(label["label"], "label")
    outliers = pd.concat([pred_out, label_out], ignore_index=True) if not pred_out.empty or not label_out.empty else pred_out
    n_days = int(score_daily.shape[0]) if not score_daily.empty else 0
    extreme_stats = _extreme_governance(outliers, n_days, register)
    daily = score_daily.join(label_daily, how="outer")
    if not coverage.empty:
        daily = daily.join(coverage[["coverage_z", "coverage_method", "coverage_flag"]], how="left")
    for ratio in (pred_ratio, label_ratio):
        if not ratio.empty:
            daily = daily.join(ratio, how="left")
    print("anomaly: ic and periods", flush=True)
    ic_flags = _ic_anomaly(ic_df, register)
    yearly_flags, monthly_flags = _period_flags(prediction, ranking, register, pred=pred, thresholds=thr)
    split = _split_compare(ic_df, test_span, register)
    print("anomaly: holdings and decoupling", flush=True)
    hold_flags = _holdings_flags(holdings, holdings_daily, positions, portana, industry_path, register, thresholds=thr)
    _decoupling_flags(prediction, portana, holdings, register, thresholds=thr, yearly_flags=yearly_flags)
    packaged = _package(
        register,
        unverifiable,
        "ANOMALY_SCREEN_COMPLETE",
        daily,
        ic_flags,
        outliers,
        yearly_flags,
        monthly_flags,
        split,
    )
    packaged["reconciliation"] = recon
    packaged["holdings_daily_flags"] = hold_flags
    packaged["strategy_context"] = context
    packaged["thresholds"] = thr
    packaged["rules_profile"] = thr.get("profile")
    packaged["extreme_stats"] = extreme_stats
    if extreme_stats.get("persistent_instruments"):
        packaged["by_instrument"] = extreme_stats["persistent_instruments"]
    return packaged


def _package(
    register: _Register,
    unverifiable: List[str],
    status: str,
    daily: pd.DataFrame,
    ic_flags: pd.DataFrame,
    outliers: pd.DataFrame,
    yearly_flags: Dict[str, List[Dict[str, str]]],
    monthly_flags: Dict[str, List[Dict[str, str]]],
    split: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """整理成页面摘要。明细 DataFrame 不放进 report.json。"""
    rows = register.rows
    for offset, row in enumerate(rows, start=1):
        row["flag_id"] = f"ANM_{offset:04d}"
    flagged = _page_flags(rows)
    instrument_counts: Dict[str, int] = {}
    if not outliers.empty:
        for code, count in outliers["instrument"].value_counts().head(20).items():
            instrument_counts[str(code)] = int(count)
    return {
        "status": status,
        "paper": False,
        "live": False,
        "no_retrain": True,
        "no_repredict": True,
        "note": "只标记，不修改原始数据。模型表现异常不是数据错误，也不改变交易资格结论。",
        "counts": _counts(rows),
        "flags": flagged,
        "top20": flagged[:20],
        "yearly_flags": yearly_flags,
        "monthly_flags": monthly_flags,
        "split_compare": split or {},
        "by_year": [{"name": year, "n": len(marks)} for year, marks in sorted(yearly_flags.items())],
        "by_month": [{"name": month, "n": len(marks)} for month, marks in sorted(monthly_flags.items())],
        "by_instrument": [{"name": name, "n": count} for name, count in instrument_counts.items()],
        "unverifiable": unverifiable,
        "n_flags": len([row for row in rows if row.get("severity") != "PASS"]),
        "_rows": rows,
        "_daily": daily,
        "_ic": ic_flags,
        "_outliers": outliers,
        "_holdings": pd.DataFrame(),
    }


def _json_ready(value: Any) -> Any:
    """把样例里的 numpy 标量收成 JSON 能写的值。"""
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (pd.Timestamp,)):
        return str(value.date())
    return value


def _summary_md(page: Dict[str, Any]) -> str:
    """给人读的异常摘要。数字与 report.json 相同。"""
    lines = [
        "# 异常数据检测",
        "",
        f"- 状态：{page.get('status')}",
        "- Paper=NO，Live=NO。未重训，未重新预测，未修改原始文件。",
        f"- {page.get('note')}",
        f"- 非通过标记：{page.get('n_flags')}",
        f"- 规则摘要：{page.get('rules_profile')}",
        f"- 规则 sha256：{page.get('rules_sha256')}",
        "",
        "## 分类计数",
        "",
        "| 类别 | ERROR | WARNING | INFO | PASS |",
        "|---|---:|---:|---:|---:|",
    ]
    for key, title in _CATEGORY_NAME.items():
        block = (page.get("counts") or {}).get(key) or {}
        lines.append(
            f"| {title} | {block.get('ERROR', 0)} | {block.get('WARNING', 0)} | {block.get('INFO', 0)} | {block.get('PASS', 0)} |"
        )
    extreme = page.get("extreme_stats") or {}
    if extreme:
        lines.extend(
            [
                "",
                "## 截面极端值频率",
                "",
                f"- 触发日数：{extreme.get('extreme_days')}",
                f"- 触发行数：{extreme.get('extreme_rows')}",
                f"- 日均触发：{extreme.get('warn_per_day')}",
            ]
        )
    recon = page.get("reconciliation") or {}
    if recon:
        lines.extend(
            [
                "",
                "## 行数对账",
                "",
                f"- pred：{recon.get('pred_total')} = {recon.get('matched_valid')} + {recon.get('matched_label_nan')} + {recon.get('pred_only')} + {recon.get('other')}（闭合 {recon.get('pred_balanced')}）",
                f"- label：{recon.get('label_total')} = {recon.get('matched_valid')} + {recon.get('matched_label_nan')} + {recon.get('label_only')} + {recon.get('other')}（闭合 {recon.get('label_balanced')}）",
            ]
        )
    lines.extend(["", "## 最严重的标记", ""])
    for row in page.get("top20") or []:
        lines.append(
            f"- `{row.get('flag_id')}` {row.get('severity')} {row.get('flag_code')} {row.get('date') or ''} {row.get('explanation')}"
        )
    split = page.get("split_compare") or {}
    if split:
        lines.extend(["", "## 切分口径", ""])
        for name, title in (
            ("qlib_test", "Qlib Test"),
            ("research_oos", "研究 OOS 2023—2026"),
            ("exclude_latest_year", "去掉最新自然年"),
            ("full_sample", "全样本"),
        ):
            block = split.get(name) or {}
            lines.append(
                f"- {title}：{block.get('actual_start') or block.get('start') or '—'} ~ {block.get('actual_end') or block.get('end') or '—'}，天数 {block.get('n_days')}，IC {block.get('ic_mean')}"
            )
        lines.append(f"- Qlib Test 覆盖全部对齐样本：{split.get('qlib_test_equals_full_sample')}")
    if page.get("unverifiable"):
        lines.extend(["", "## 不可验证", ""])
        for item in page["unverifiable"]:
            lines.append(f"- {item}")
    lines.append("")
    lines.append(f"源文件未改：{page.get('source_unchanged')}")
    lines.append("")
    return "\n".join(lines)


def write_anomaly(
    out_dir: Path,
    result: Dict[str, Any],
    source_before: Dict[str, Optional[str]],
    source_paths: Dict[str, Optional[Path]],
) -> Dict[str, Any]:
    """把明细落到 anomaly/，并返回放进 report.json 的摘要。"""
    anomaly_dir = out_dir / "anomaly"
    anomaly_dir.mkdir(parents=True, exist_ok=True)
    source_after = _hash_map(source_paths)
    unchanged = source_before == source_after
    holdings = result.get("holdings_daily_flags")
    # 明细表不进页面 JSON。holdings_daily_flags 是 DataFrame，必须排除。
    page = {
        key: value
        for key, value in result.items()
        if not str(key).startswith("_") and key != "holdings_daily_flags"
    }
    page["source_unchanged"] = unchanged
    page["source_sha256"] = source_after
    page = _json_ready(page)
    rows = _json_ready(result.get("_rows") or [])
    pd.DataFrame(rows).drop(columns=["examples"], errors="ignore").to_csv(anomaly_dir / "anomaly_register.csv", index=False)
    daily = result.get("_daily")
    if isinstance(daily, pd.DataFrame) and not daily.empty:
        daily.reset_index().to_csv(anomaly_dir / "daily_data_quality.csv", index=False)
    else:
        pd.DataFrame().to_csv(anomaly_dir / "daily_data_quality.csv", index=False)
    ic_flags = result.get("_ic")
    if isinstance(ic_flags, pd.DataFrame) and not ic_flags.empty:
        ic_flags.to_csv(anomaly_dir / "daily_ic_anomaly.csv", index=False)
    else:
        pd.DataFrame().to_csv(anomaly_dir / "daily_ic_anomaly.csv", index=False)
    monthly_rows = []
    for month, marks in (page.get("monthly_flags") or {}).items():
        monthly_rows.append({"month": month, "flags": ",".join(item["code"] for item in marks)})
    pd.DataFrame(monthly_rows).to_csv(anomaly_dir / "monthly_anomaly.csv", index=False)
    yearly_rows = []
    for year, marks in (page.get("yearly_flags") or {}).items():
        yearly_rows.append({"year": year, "flags": ",".join(item["code"] for item in marks)})
    pd.DataFrame(yearly_rows).to_csv(anomaly_dir / "yearly_anomaly.csv", index=False)
    outliers = result.get("_outliers")
    if isinstance(outliers, pd.DataFrame) and not outliers.empty:
        outliers.to_parquet(anomaly_dir / "cross_sectional_outliers.parquet", index=False)
    else:
        pd.DataFrame(columns=["date", "instrument", "field", "value", "robust_z"]).to_parquet(
            anomaly_dir / "cross_sectional_outliers.parquet", index=False
        )
    if not isinstance(holdings, pd.DataFrame):
        holdings = pd.DataFrame()
    holdings.to_csv(anomaly_dir / "holdings_anomaly.csv", index=False)
    # 写入本 Run 解析后的阈值，并对其内容取 hash，便于历史报告对比
    rules_payload = page.get("thresholds") or RULES
    rules_text = json.dumps(rules_payload, ensure_ascii=False, indent=2, sort_keys=True)
    rules_sha = hashlib.sha256(rules_text.encode("utf-8")).hexdigest()
    page["rules_sha256"] = rules_sha
    (anomaly_dir / "anomaly_rules.json").write_text(rules_text, encoding="utf-8")
    (anomaly_dir / "anomaly_summary.md").write_text(_summary_md(page), encoding="utf-8")
    manifest = {
        "status": page.get("status"),
        "source_unchanged": unchanged,
        "source_sha256_before": source_before,
        "source_sha256_after": source_after,
        "rules_sha256": rules_sha,
        "paper": False,
        "live": False,
        "note": "检测不修改这些源文件。源文件与规则 sha256 前后一致才可对比历史 anomaly 报告。",
    }
    (anomaly_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    # 页面不需要内部表
    page.pop("_rows", None)
    return page
