#!/usr/bin/env python3
"""冻结 Run 验证：只读 MLflow 产物，重算预测与分层，并写独立报告。

不调用 model.predict，不重训，不重跑 T+1 账本，不改 EP Forward，不开 Paper/Live。
Qlib 原 PortAna 只作为「当时那次回测」摘录，不当成交易资格。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urlparse

import numpy as np
import pandas as pd

import qlib
from qlib.constant import REG_CN
from qlib.contrib.evaluate import risk_analysis
from qlib.workflow import R

import verify_anomaly as anomaly_screen

# 本文件在 examples/ 下；控制台数据与 Forward 日记都相对仓库根定位
_EXAMPLES = Path(__file__).resolve().parent
_REPO = _EXAMPLES.parent
_RUNS = _EXAMPLES / "console" / "data" / "runs"
_DEFAULT_OUT = _RUNS / "verifications"
_FORWARD_ROOT = (
    _REPO.parent
    / "alphalens"
    / "alphalens"
    / "examples"
    / "factor_lab_output"
    / "EP_Shadow_Forward_Run_v1"
)
_FORWARD_FILES = (
    "forward_gate.json",
    "REPORT.md",
    "forward_signal_log.csv",
    "forward_execution_log.csv",
    "forward_reconciliation.csv",
)

# 页面与 Markdown 共用的产物说明。model 是目录，其余是文件。
_ARTIFACT_SPECS: Tuple[Tuple[str, str], ...] = (
    ("params.pkl", "通常是训练后的模型对象，不是实验跟踪里的 params/ 超参数"),
    ("model.pkl", "部分工作流使用的模型文件名"),
    ("model.bin", "部分模型的二进制保存"),
    ("model", "深度学习检查点目录"),
    ("pred.pkl", "已保存的预测分数"),
    ("label.pkl", "与预测对齐的标签"),
    ("sig_analysis/ic.pkl", "存档日度 IC"),
    ("sig_analysis/ric.pkl", "存档日度 Rank IC"),
    ("sig_analysis/long_short_r.pkl", "存档多空收益序列"),
    ("sig_analysis/long_avg_r.pkl", "存档多头平均收益序列"),
    ("portfolio_analysis/report_normal_1day.pkl", "Qlib 原回测日频收益"),
    ("portfolio_analysis/report_normal.pkl", "Qlib 原回测收益（无频率后缀）"),
    ("portfolio_analysis/positions_normal_1day.pkl", "Qlib 原回测日频持仓"),
    ("portfolio_analysis/positions_normal.pkl", "Qlib 原回测持仓（无频率后缀）"),
    ("portfolio_analysis/port_analysis_1day.pkl", "Qlib 原组合风险分析"),
    ("portfolio_analysis/port_analysis.pkl", "Qlib 原组合风险分析（无频率后缀）"),
    ("portfolio_analysis/indicator_analysis_1day.pkl", "成交指标，不是券商真实成交"),
    ("portfolio_analysis/indicator_analysis.pkl", "成交指标（无频率后缀）"),
)
_RISK_KEYS = ("mean", "std", "annualized_return", "information_ratio", "max_drawdown")
_TOPKS = (10, 20, 50)
_ROLL_WINDOWS = (21, 63, 126)
_LABEL_NOTE = "以下是标签空间的平均收益，不是扣费、整手、涨跌停之后的交易收益。"
_PORTANA_NOTE = (
    "这是训练时写入的 Qlib 原 PortAna（成交价、频率、成本都沿用当时配置）。"
    "不能把它当成 T+1 Open 协议下的交易资格。本次没有重跑交易账本。"
)


def parse_args() -> argparse.Namespace:
    """命令行：实验名必填，recorder 缺省时取最新一条已完成记录。"""
    parser = argparse.ArgumentParser(description="冻结 Run 验证（只读产物，写报告）")
    parser.add_argument("--exp_name", required=True, help="MLflow 实验名")
    parser.add_argument("--recorder_id", default=None, help="指定 recorder；默认最新 FINISHED")
    parser.add_argument("--provider_uri", default="~/.qlib/qlib_data/cn_data")
    parser.add_argument("--out_dir", default=None, help="报告根目录，默认 console/data/runs/verifications")
    return parser.parse_args()


def _num(value: Any) -> Optional[float]:
    """转成有限浮点；缺失或 NaN 写成 None，方便 JSON。"""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number


def _fmt(value: Any, digits: int = 4) -> str:
    """Markdown 用的定长小数；空值用破折号。"""
    number = _num(value)
    if number is None:
        return "—"
    return f"{number:.{digits}f}"


def _fmt_pct(value: Any, digits: int = 2) -> str:
    """把比率格式化成百分数。"""
    number = _num(value)
    if number is None:
        return "—"
    return f"{number * 100:.{digits}f}%"


def _sha256(path: Path) -> Optional[str]:
    """流式 sha256。目录或缺失文件返回 None。"""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _dir_size(path: Path) -> int:
    """目录内普通文件的字节合计。"""
    total = 0
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    for item in path.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return total


def snapshot_forward(root: Path) -> Dict[str, Any]:
    """只读记录 Forward 关键文件的大小、mtime 和 sha256。"""
    files: Dict[str, Any] = {}
    for name in _FORWARD_FILES:
        path = root / name
        files[name] = {
            "exists": path.exists(),
            "mtime": path.stat().st_mtime if path.exists() else None,
            "sha256": _sha256(path) if path.is_file() else None,
            "size": path.stat().st_size if path.exists() else None,
        }
    return {
        "root_exists": root.exists(),
        "files": files,
        "status": "OK" if root.exists() else "MISSING_ROOT",
    }


def _forward_changed(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    """对比两次指纹，返回有变化的相对路径。"""
    changed: List[str] = []
    for name, left in before.get("files", {}).items():
        right = after.get("files", {}).get(name, {})
        if left.get("sha256") != right.get("sha256") or left.get("mtime") != right.get("mtime"):
            changed.append(name)
    return changed


def _artifact_root(recorder) -> Optional[Path]:
    """把 recorder 的 artifact URI 转成本地目录。"""
    try:
        uri = recorder.get_artifact_uri()
    except Exception as exc:  # noqa: BLE001 — 没有 URI 时清单照样能标缺失
        print(f"artifact uri unavailable: {exc}", flush=True)
        return None
    if not uri:
        return None
    if str(uri).startswith("file:"):
        return Path(unquote(urlparse(str(uri)).path))
    return Path(str(uri))


def _latest_recorder(exp_name: str, recorder_id: Optional[str] = None):
    """按实验名取 recorder。指定 id 时精确获取，否则用最新 FINISHED。"""
    if recorder_id:
        return R.get_recorder(recorder_id=recorder_id, experiment_name=exp_name)
    experiment = R.get_exp(experiment_name=exp_name, create=False)
    recorders = experiment.list_recorders(rtype="list")
    if not recorders:
        raise RuntimeError(f"实验 {exp_name!r} 没有任何 recorder")
    finished = [item for item in recorders if getattr(item, "status", None) == "FINISHED"]
    candidates = finished or list(recorders)
    candidates.sort(key=lambda item: getattr(item, "start_time", None) or "", reverse=True)
    return candidates[0]


def _recorder_id(recorder) -> str:
    """兼容不同 Recorder 对象上的 id 字段。"""
    info = getattr(recorder, "info", None)
    if isinstance(info, dict) and info.get("id"):
        return str(info["id"])
    rid = getattr(recorder, "id", None)
    return str(rid) if rid else ""


def _load_object(recorder, name: str):
    """读取一个 artifact。缺失或损坏时返回 None，不中断整份报告。"""
    try:
        return recorder.load_object(name)
    except Exception as exc:  # noqa: BLE001
        print(f"skip artifact {name}: {exc}", flush=True)
        return None


def _stat_rel(root: Optional[Path], rel: str) -> Dict[str, Any]:
    """清点一个相对 artifact 根的文件或目录。"""
    path = (root / rel) if root is not None else None
    exists = bool(path and path.exists())
    is_dir = bool(path and path.is_dir())
    size = _dir_size(path) if exists and path is not None else 0
    digest = _sha256(path) if exists and path is not None and path.is_file() else None
    return {
        "name": rel,
        "exists": exists,
        "is_dir": is_dir,
        "size_bytes": int(size) if exists else 0,
        "sha256": digest,
        "load_note": "",
    }


def _naive_index(index: pd.Index) -> pd.DatetimeIndex:
    """统一成无时区的日期，避免和存档 IC 对不齐。"""
    dates = pd.to_datetime(index)
    if getattr(dates, "tz", None) is not None:
        dates = dates.tz_localize(None)
    return pd.DatetimeIndex(dates).normalize()


def _as_frame(obj: Any, value_name: str) -> Optional[pd.DataFrame]:
    """把 pred/label 收成 MultiIndex(datetime, instrument) 的表。"""
    if obj is None:
        return None
    if isinstance(obj, pd.Series):
        frame = obj.to_frame(value_name)
    elif isinstance(obj, pd.DataFrame):
        frame = obj.copy()
        if frame.empty:
            return frame
        if value_name not in frame.columns:
            frame = frame.rename(columns={frame.columns[0]: value_name})
    else:
        return None
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels < 2:
        return None
    dates = _naive_index(frame.index.get_level_values(0))
    instruments = frame.index.get_level_values(1).astype(str)
    frame.index = pd.MultiIndex.from_arrays([dates, instruments], names=["datetime", "instrument"])
    return frame


def _parse_span(text: Any) -> Optional[Tuple[str, str]]:
    """从参数字符串里抽出一对日期。

    MLflow 里常见两种写法：``2026-01-05``，以及 ``datetime.date(2026, 1, 5)``。
    """
    import re

    raw = str(text)
    found = re.findall(r"\d{4}-\d{2}-\d{2}", raw)
    if len(found) < 2:
        dated = re.findall(r"date\(\s*(\d{4})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})\s*\)", raw)
        found = [f"{int(year):04d}-{int(month):02d}-{int(day):02d}" for year, month, day in dated]
    if len(found) < 2:
        return None
    start, end = found[0], found[1]
    if start > end:
        start, end = end, start
    return start, end


def _extract_segments(params: Dict[str, Any]) -> Dict[str, Tuple[str, str]]:
    """从 recorder 参数里找 train/valid/test 日期段。找不到的段不填。"""
    found: Dict[str, Tuple[str, str]] = {}
    for key, value in params.items():
        lowered = str(key).lower().replace("-", "_")
        for name in ("train", "valid", "test"):
            tail = lowered.split(".")[-1].split("/")[-1]
            if tail in {name, f"{name}_start", f"segments_{name}"} or lowered.endswith(f"segments.{name}"):
                span = _parse_span(value)
                if span and name not in found:
                    found[name] = span
            elif name in {"train", "valid", "test"} and (lowered.endswith(f"_{name}") or lowered.endswith(f".{name}")):
                span = _parse_span(value)
                if span and name not in found:
                    found[name] = span
    return found


def _segment_overlaps(segments: Dict[str, Tuple[str, str]]) -> List[Dict[str, str]]:
    """检查已读到的分段是否在日期上重叠（闭区间）。"""
    names = [name for name in ("train", "valid", "test") if name in segments]
    overlaps: List[Dict[str, str]] = []
    for i, left in enumerate(names):
        a0, a1 = segments[left]
        for right in names[i + 1 :]:
            b0, b1 = segments[right]
            if a0 <= b1 and b0 <= a1:
                overlaps.append({"a": left, "b": right, "a_range": f"{a0}~{a1}", "b_range": f"{b0}~{b1}"})
    return overlaps


def _rank_corr(left: np.ndarray, right: np.ndarray) -> float:
    """Spearman：先平均秩，再做 Pearson。常数序列返回 NaN。"""
    if len(left) < 5:
        return float("nan")
    rank_left = pd.Series(left).rank(method="average").to_numpy(dtype=float)
    rank_right = pd.Series(right).rank(method="average").to_numpy(dtype=float)
    if np.nanstd(rank_left) == 0 or np.nanstd(rank_right) == 0:
        return float("nan")
    return float(np.corrcoef(rank_left, rank_right)[0, 1])


def _newey_west_t(values: np.ndarray) -> Tuple[Optional[float], Optional[int]]:
    """日度 IC 均值的 Newey-West t。滞后阶用 floor(4*(n/100)^(2/9))。"""
    series = np.asarray(values, dtype=float)
    series = series[np.isfinite(series)]
    count = int(series.size)
    if count < 8:
        return None, None
    lag = int(np.floor(4.0 * (count / 100.0) ** (2.0 / 9.0)))
    lag = max(0, min(lag, count - 2))
    mean = float(series.mean())
    demeaned = series - mean
    variance = float(np.dot(demeaned, demeaned) / count)
    for step in range(1, lag + 1):
        weight = 1.0 - step / (lag + 1.0)
        gamma = float(np.dot(demeaned[step:], demeaned[:-step]) / count)
        variance += 2.0 * weight * gamma
    if not np.isfinite(variance) or variance <= 0:
        return None, lag
    standard_error = float(np.sqrt(variance / count))
    if standard_error == 0:
        return None, lag
    return mean / standard_error, lag


def _ic_summary(frame: pd.DataFrame) -> Dict[str, Any]:
    """由日度 IC 表汇总均值、ICIR、正值比例和 Newey-West t。"""
    ic = frame["ic"].dropna() if "ic" in frame else pd.Series(dtype=float)
    ric = frame["rank_ic"].dropna() if "rank_ic" in frame else pd.Series(dtype=float)

    def _pack(series: pd.Series) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float]]:
        if series.empty:
            return None, None, None, None
        mean = float(series.mean())
        std = float(series.std(ddof=1)) if len(series) > 1 else float("nan")
        icir = mean / std if np.isfinite(std) and std != 0 else float("nan")
        positive = float((series > 0).mean())
        return _num(mean), _num(std), _num(icir), _num(positive)

    ic_mean, ic_std, icir, ic_pos = _pack(ic)
    ric_mean, ric_std, ricir, ric_pos = _pack(ric)
    t_stat, lag = _newey_west_t(ic.to_numpy())
    return {
        "ic_mean": ic_mean,
        "ic_std": ic_std,
        "icir": icir,
        "ic_positive_ratio": ic_pos,
        "rank_ic_mean": ric_mean,
        "rank_ic_std": ric_std,
        "rank_icir": ricir,
        "rank_ic_positive_ratio": ric_pos,
        "nw_t": _num(t_stat),
        "nw_lag": lag,
        "n_days": int(ic.shape[0]),
    }


def _walk_days(aligned: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """逐日计算 IC、五分组、TopK 和多头/多空。

    分组按当日分数排序后等数量切开，避免 qcut 在并列分数上丢组。
    TopK 当天股票数不足 K 时跳过该日，避免把全样本当成 Top10。
    """
    ic_rows: List[Tuple[Any, float, float, int]] = []
    q_rows: List[Tuple[Any, int, float, float]] = []
    top_rows: List[Tuple[Any, int, float, float]] = []
    ls_rows: List[Tuple[Any, float, float, float]] = []
    grouped = aligned.groupby(level=0, sort=True)
    for i, (day, group) in enumerate(grouped):
        if i and i % 400 == 0:
            print(f"scanned {i} days", flush=True)
        scores = group["score"].to_numpy(dtype=float)
        labels = group["label"].to_numpy(dtype=float)
        count = int(scores.size)
        ic = float("nan")
        ric = float("nan")
        if count >= 5 and np.nanstd(scores) > 0 and np.nanstd(labels) > 0:
            ic = float(np.corrcoef(scores, labels)[0, 1])
            ric = _rank_corr(scores, labels)
        ic_rows.append((day, ic, ric, count))
        if count >= 5:
            universe = float(np.nanmean(labels))
            order = np.argsort(scores, kind="mergesort")
            edges = [int(round(bucket * count / 5)) for bucket in range(6)]
            edges[0] = 0
            edges[-1] = count
            for bucket in range(1, 6):
                if edges[bucket] < edges[bucket - 1]:
                    edges[bucket] = edges[bucket - 1]
            for quantile in range(5):
                chosen = order[edges[quantile] : edges[quantile + 1]]
                if chosen.size == 0:
                    continue
                q_rows.append((day, quantile + 1, float(np.mean(labels[chosen])), universe))
        for k in _TOPKS:
            if count < k:
                continue
            chosen = np.argpartition(scores, -k)[-k:]
            top_rows.append((day, k, float(np.mean(labels[chosen])), float(np.mean(labels))))
        if count >= 10:
            width = max(int(np.floor(count * 0.2)), 1)
            order = np.argsort(scores, kind="mergesort")
            short_mean = float(np.mean(labels[order[:width]]))
            long_mean = float(np.mean(labels[order[-width:]]))
            ls_rows.append((day, long_mean, short_mean, long_mean - short_mean))
    ic_df = pd.DataFrame(ic_rows, columns=["date", "ic", "rank_ic", "n"])
    q_df = pd.DataFrame(q_rows, columns=["date", "q", "mean_label", "universe"])
    top_df = pd.DataFrame(top_rows, columns=["date", "k", "mean_label", "universe"])
    ls_df = pd.DataFrame(ls_rows, columns=["date", "long20", "short20", "long_short"])
    for frame in (ic_df, q_df, top_df, ls_df):
        if not frame.empty:
            frame["date"] = _naive_index(frame["date"])
    return ic_df, q_df, top_df, ls_df


def _slice_definitions(
    dates: pd.Series, test_span: Optional[Tuple[str, str]], latest_year: Optional[int]
) -> List[Tuple[str, pd.Series]]:
    """全样本、可读到的官方 OOS、去掉最新自然年。"""
    masks: List[Tuple[str, pd.Series]] = [("全样本", pd.Series(True, index=dates.index))]
    if test_span is not None:
        start = pd.Timestamp(test_span[0])
        end = pd.Timestamp(test_span[1])
        masks.append(("OOS", (dates >= start) & (dates <= end)))
    if latest_year is not None:
        masks.append(("去掉最新自然年", dates.dt.year < latest_year))
    return masks


def _quantile_table(frame: pd.DataFrame) -> Tuple[List[Dict[str, Any]], Optional[bool]]:
    """五分组均值。单调指 Q1 到 Q5 的平均标签不下降。"""
    rows: List[Dict[str, Any]] = []
    if frame.empty:
        for quantile in range(1, 6):
            rows.append({"q": f"Q{quantile}", "mean_label": None, "excess": None, "n_days": 0})
        return rows, None
    worked = frame.copy()
    worked["excess"] = worked["mean_label"] - worked["universe"]
    for quantile in range(1, 6):
        part = worked[worked["q"] == quantile]
        rows.append(
            {
                "q": f"Q{quantile}",
                "mean_label": _num(part["mean_label"].mean()) if not part.empty else None,
                "excess": _num(part["excess"].mean()) if not part.empty else None,
                "n_days": int(part["date"].nunique()) if not part.empty else 0,
            }
        )
    means = [row["mean_label"] for row in rows]
    if any(item is None for item in means):
        return rows, None
    monotonic = all(means[i] <= means[i + 1] + 1e-15 for i in range(4))
    return rows, bool(monotonic)


def _filter_dates(frame: pd.DataFrame, mask_by_date: pd.Series) -> pd.DataFrame:
    """按日期布尔序列过滤日频结果。mask 的 index 是日期。"""
    if frame.empty:
        return frame
    allowed = set(mask_by_date.index[mask_by_date.fillna(False).astype(bool)])
    return frame[frame["date"].isin(allowed)]


def _date_mask_frame(dates: pd.Series, test_span: Optional[Tuple[str, str]], latest_year: Optional[int]):
    """给一组日期生成切分掩码。dates 可以重复（分组表里同一天有多行）。"""
    unique = pd.Series(pd.to_datetime(pd.unique(dates)))
    unique.index = unique
    return _slice_definitions(unique, test_span, latest_year)


def _summarize_prediction(
    ic_df: pd.DataFrame, test_span: Optional[Tuple[str, str]], latest_year: Optional[int]
) -> Dict[str, Any]:
    """预测层：切分汇总、分年、分月、滚动 IC。"""
    if ic_df.empty:
        return {
            "status": "缺失",
            "slices": [],
            "yearly": [],
            "monthly": [],
            "rolling": [],
            "note": "没有可用于重算的对齐样本。",
        }
    unique_dates = pd.Series(ic_df["date"].drop_duplicates().sort_values())
    unique_dates.index = pd.RangeIndex(len(unique_dates))
    slices = []
    for name, mask in _slice_definitions(unique_dates.reset_index(drop=True), test_span, latest_year):
        chosen = set(unique_dates.reset_index(drop=True)[mask.to_numpy()].tolist())
        part = ic_df[ic_df["date"].isin(chosen)]
        summary = _ic_summary(part)
        summary["name"] = name
        slices.append(summary)
    yearly = []
    for year, part in ic_df.groupby(ic_df["date"].dt.year):
        summary = _ic_summary(part)
        summary["year"] = int(year)
        yearly.append(summary)
    monthly = []
    month_key = ic_df["date"].dt.to_period("M").astype(str)
    for month, part in ic_df.groupby(month_key):
        summary = _ic_summary(part)
        summary["month"] = str(month)
        monthly.append(summary)
    rolling = []
    ordered = ic_df.sort_values("date")
    ic_series = ordered["ic"]
    for window in _ROLL_WINDOWS:
        rolled = ic_series.rolling(window, min_periods=window).mean().dropna()
        rolling.append(
            {
                "window": window,
                "n": int(rolled.shape[0]),
                "mean": _num(rolled.mean()) if not rolled.empty else None,
                "min": _num(rolled.min()) if not rolled.empty else None,
                "max": _num(rolled.max()) if not rolled.empty else None,
                "last": _num(rolled.iloc[-1]) if not rolled.empty else None,
                "positive_ratio": _num((rolled > 0).mean()) if not rolled.empty else None,
            }
        )
    return {
        "status": "已计算",
        "slices": slices,
        "yearly": yearly,
        "monthly": monthly,
        "rolling": rolling,
        "note": "IC 与 Rank IC 由冻结的 pred 与 label 重算。滚动窗口基于全样本日度 IC。",
    }


def _concentration_note(yearly: Sequence[Dict[str, Any]]) -> str:
    """正 IC 是否集中在少数年份。这是观察说明，不作为失败判定。"""
    positive = [(row["year"], row["ic_mean"]) for row in yearly if _num(row.get("ic_mean")) and row["ic_mean"] > 0]
    if not positive:
        return "分年 IC 均值没有正贡献年份，或样本不足。"
    total = sum(value for _, value in positive)
    year, value = max(positive, key=lambda item: item[1])
    share = value / total if total else 0.0
    text = f"正 IC 年份里，{year} 年占各年正 IC 均值之和的 {share:.0%}。"
    if share >= 0.5:
        text += " 正贡献集中在少数年份，只能当观察，不能据此认为预测稳定。"
    return text


def _summarize_ranking(
    q_df: pd.DataFrame,
    top_df: pd.DataFrame,
    test_span: Optional[Tuple[str, str]],
    latest_year: Optional[int],
) -> Dict[str, Any]:
    """排序层：五分组、分年单调性、Top10/20/50。"""
    if q_df.empty and top_df.empty:
        return {"status": "缺失", "quantile_slices": [], "quantile_by_year": [], "topk": [], "topk_by_year": []}
    quantile_slices = []
    if not q_df.empty:
        for name, mask in _date_mask_frame(q_df["date"], test_span, latest_year):
            allowed = set(pd.to_datetime(q_df["date"]).drop_duplicates()[mask.to_numpy()])
            rows, monotonic = _quantile_table(q_df[q_df["date"].isin(allowed)])
            quantile_slices.append({"name": name, "rows": rows, "monotonic": monotonic})
    by_year = []
    if not q_df.empty:
        for year, part in q_df.groupby(q_df["date"].dt.year):
            rows, monotonic = _quantile_table(part)
            by_year.append({"year": int(year), "rows": rows, "monotonic": monotonic})
    topk = []
    topk_by_year = []
    if not top_df.empty:
        worked = top_df.copy()
        worked["excess"] = worked["mean_label"] - worked["universe"]
        for name, mask in _date_mask_frame(worked["date"], test_span, latest_year):
            allowed = set(pd.to_datetime(worked["date"]).drop_duplicates()[mask.to_numpy()])
            part = worked[worked["date"].isin(allowed)]
            for k in _TOPKS:
                chunk = part[part["k"] == k]
                topk.append(
                    {
                        "slice": name,
                        "k": k,
                        "mean_label": _num(chunk["mean_label"].mean()) if not chunk.empty else None,
                        "excess": _num(chunk["excess"].mean()) if not chunk.empty else None,
                        "n_days": int(chunk["date"].nunique()) if not chunk.empty else 0,
                    }
                )
        for year, part in worked.groupby(worked["date"].dt.year):
            row: Dict[str, Any] = {"year": int(year)}
            for k in _TOPKS:
                chunk = part[part["k"] == k]
                row[f"top{k}_mean_label"] = _num(chunk["mean_label"].mean()) if not chunk.empty else None
                row[f"top{k}_excess"] = _num(chunk["excess"].mean()) if not chunk.empty else None
                row[f"top{k}_n_days"] = int(chunk["date"].nunique()) if not chunk.empty else 0
            topk_by_year.append(row)
    return {
        "status": "已计算",
        "quantile_slices": quantile_slices,
        "quantile_by_year": by_year,
        "topk": topk,
        "topk_by_year": topk_by_year,
        "note": _LABEL_NOTE,
    }


def _summarize_long_short(
    ls_df: pd.DataFrame, test_span: Optional[Tuple[str, str]], latest_year: Optional[int]
) -> Dict[str, Any]:
    """用预测分数重算前 20% 多头和前后 20% 多空，单位仍是标签。"""
    slices = []
    by_year = []
    if ls_df.empty:
        return {"status": "缺失", "slices": [], "by_year": [], "note": _LABEL_NOTE}
    for name, mask in _date_mask_frame(ls_df["date"], test_span, latest_year):
        allowed = set(pd.to_datetime(ls_df["date"]).drop_duplicates()[mask.to_numpy()])
        part = ls_df[ls_df["date"].isin(allowed)]
        slices.append(
            {
                "name": name,
                "long20": _num(part["long20"].mean()) if not part.empty else None,
                "short20": _num(part["short20"].mean()) if not part.empty else None,
                "long_short": _num(part["long_short"].mean()) if not part.empty else None,
                "n_days": int(part.shape[0]),
            }
        )
    for year, part in ls_df.groupby(ls_df["date"].dt.year):
        by_year.append(
            {
                "year": int(year),
                "long20": _num(part["long20"].mean()),
                "short20": _num(part["short20"].mean()),
                "long_short": _num(part["long_short"].mean()),
                "n_days": int(part.shape[0]),
            }
        )
    return {"status": "已计算", "slices": slices, "by_year": by_year, "note": _LABEL_NOTE}


def _series_from_artifact(obj: Any) -> Optional[pd.Series]:
    """把存档的 IC 或收益序列收成按日索引的 Series。"""
    if obj is None:
        return None
    if isinstance(obj, pd.DataFrame):
        if obj.empty:
            return None
        series = obj.iloc[:, 0]
    elif isinstance(obj, pd.Series):
        series = obj
    else:
        return None
    series = series.copy()
    series.index = _naive_index(series.index)
    return series.sort_index()


def _compare_saved(recomputed: pd.Series, saved: Optional[pd.Series]) -> Dict[str, Any]:
    """重算日度序列和存档序列的相关系数、均值差。不以存档覆盖重算。"""
    if saved is None or recomputed.empty:
        return {"available": False, "n": 0, "corr": None, "mean_diff": None}
    left = recomputed.copy()
    left.index = _naive_index(left.index)
    right = saved.copy()
    right.index = _naive_index(right.index)
    joined = left.to_frame("recomputed").join(right.to_frame("saved"), how="inner").dropna()
    if joined.empty:
        return {"available": True, "n": 0, "corr": None, "mean_diff": None}
    corr = joined["recomputed"].corr(joined["saved"])
    diff = (joined["recomputed"] - joined["saved"]).mean()
    return {"available": True, "n": int(joined.shape[0]), "corr": _num(corr), "mean_diff": _num(diff)}


def _saved_return_summary(series: Optional[pd.Series]) -> Dict[str, Any]:
    """存档多头/多空序列的均值与算术累计。"""
    if series is None or series.dropna().empty:
        return {"available": False, "mean": None, "sum": None, "n": 0}
    clean = series.dropna()
    return {"available": True, "mean": _num(clean.mean()), "sum": _num(clean.sum()), "n": int(clean.shape[0])}


def _risk_dict(series: pd.Series) -> Dict[str, Optional[float]]:
    """用 Qlib 日频 risk_analysis（均值 × 238）摘一组风险数。"""
    clean = series.dropna()
    empty = {key: None for key in _RISK_KEYS}
    if clean.empty:
        return empty
    try:
        block = risk_analysis(clean, freq="day")["risk"]
    except Exception as exc:  # noqa: BLE001
        print(f"risk_analysis failed: {exc}", flush=True)
        return empty
    return {key: _num(block[key]) if key in block.index else None for key in _RISK_KEYS}


def _summarize_portana(report: Any, port_name: Optional[str], report_name: Optional[str]) -> Dict[str, Any]:
    """从 report_normal 重算组合指标和分年超额。port_analysis 只记录是否存在。"""
    if not isinstance(report, pd.DataFrame) or report.empty:
        return {
            "status": "缺失",
            "report_file": report_name,
            "port_analysis_file": port_name,
            "blocks": {},
            "cum_cost": None,
            "n_days": 0,
            "yearly": [],
            "note": _PORTANA_NOTE,
        }
    frame = report.copy()
    frame.index = _naive_index(frame.index)
    if "return" not in frame.columns or "bench" not in frame.columns:
        return {
            "status": "缺失",
            "report_file": report_name,
            "port_analysis_file": port_name,
            "blocks": {},
            "cum_cost": None,
            "n_days": int(frame.shape[0]),
            "yearly": [],
            "note": _PORTANA_NOTE + " report 缺少 return/bench 列。",
        }
    returns = frame["return"].astype(float)
    bench = frame["bench"].astype(float)
    cost = frame["cost"].astype(float) if "cost" in frame.columns else pd.Series(0.0, index=frame.index)
    excess = returns - bench
    excess_cost = returns - bench - cost
    blocks = {
        "return": _risk_dict(returns),
        "benchmark": _risk_dict(bench),
        "excess_without_cost": _risk_dict(excess),
        "excess_with_cost": _risk_dict(excess_cost),
    }
    yearly = []
    for year, part_ret in returns.groupby(returns.index.year):
        part_bench = bench.reindex(part_ret.index)
        part_cost = cost.reindex(part_ret.index).fillna(0.0)
        part_ex = part_ret - part_bench
        part_ex_cost = part_ret - part_bench - part_cost
        # return_std 供收益-信号脱节检测使用，只读计算，不回写 mlruns
        yearly.append(
            {
                "year": int(year),
                "annualized_return": _risk_dict(part_ret)["annualized_return"],
                "annualized_bench": _risk_dict(part_bench)["annualized_return"],
                "annualized_excess_without_cost": _risk_dict(part_ex)["annualized_return"],
                "annualized_excess_with_cost": _risk_dict(part_ex_cost)["annualized_return"],
                "cum_excess_with_cost": _num(part_ex_cost.sum()),
                "cum_cost": _num(part_cost.sum()),
                "return_std": _num(part_ret.dropna().std()),
                "n_days": int(part_ret.dropna().shape[0]),
            }
        )
    return {
        "status": "已计算",
        "report_file": report_name,
        "port_analysis_file": port_name,
        "blocks": blocks,
        "cum_cost": _num(cost.sum()),
        "n_days": int(returns.dropna().shape[0]),
        "yearly": yearly,
        "note": _PORTANA_NOTE + " 年化是日均 × 238，不满一年也会外推。累计超额是算术相加，不是复利。",
    }


def _position_day(pos) -> Optional[Dict[str, float]]:
    """从一天的 Position 取出持股数、最大权重、现金占比和权重字典。"""
    try:
        weights = pos.get_stock_weight_dict(only_stock=False)
        cash = float(pos.get_cash())
        account = pos.position.get("now_account_value") if hasattr(pos, "position") else None
        if account is None and hasattr(pos, "calculate_value"):
            account = pos.calculate_value()
        account_value = float(account) if account is not None else float("nan")
    except Exception as exc:  # noqa: BLE001
        print(f"position day skipped: {exc}", flush=True)
        return None
    clean = {str(code): float(weight) for code, weight in weights.items() if _num(weight) is not None}
    max_weight = max(clean.values()) if clean else 0.0
    cash_ratio = cash / account_value if account_value and np.isfinite(account_value) and account_value != 0 else float("nan")
    return {
        "n_hold": float(len(clean)),
        "max_weight": float(max_weight),
        "cash_ratio": float(cash_ratio),
        "weights": clean,
    }


def _summarize_holdings(positions: Any, positions_name: Optional[str]) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """持仓行为：持股数、集中度、现金、相邻日换手。不重放成交约束。"""
    empty = pd.DataFrame(columns=["date", "n_hold", "max_weight", "cash_ratio", "turnover"])
    if not isinstance(positions, dict) or not positions:
        return {
            "status": "缺失",
            "positions_file": positions_name,
            "summary": {},
            "yearly": [],
            "note": "没有可读的 positions。涨跌停、停牌、整手成交率本次不可验证。",
        }, empty
    rows = []
    previous: Dict[str, float] = {}
    first = True
    for day in sorted(positions.keys()):
        parsed = _position_day(positions[day])
        if parsed is None:
            continue
        weights = parsed.pop("weights")
        turnover = None
        if not first:
            codes = set(previous) | set(weights)
            # 单边换手：权重变化的 L1 距离除以 2。第一天没有对照，留空。
            turnover = 0.5 * sum(abs(weights.get(code, 0.0) - previous.get(code, 0.0)) for code in codes)
        first = False
        previous = weights
        rows.append(
            {
                "date": pd.Timestamp(day).normalize(),
                "n_hold": parsed["n_hold"],
                "max_weight": parsed["max_weight"],
                "cash_ratio": parsed["cash_ratio"],
                "turnover": turnover,
            }
        )
    daily = pd.DataFrame(rows)
    if daily.empty:
        return {
            "status": "缺失",
            "positions_file": positions_name,
            "summary": {},
            "yearly": [],
            "note": "持仓对象无法解析。",
        }, empty
    holds = daily["n_hold"].dropna()
    turns = daily["turnover"].dropna()
    summary = {
        "n_days": int(daily.shape[0]),
        "avg_n_hold": _num(holds.mean()),
        "n_hold_p50": _num(holds.quantile(0.5)),
        "n_hold_p90": _num(holds.quantile(0.9)),
        "avg_max_weight": _num(daily["max_weight"].mean()),
        "avg_cash_ratio": _num(daily["cash_ratio"].mean()),
        "avg_turnover": _num(turns.mean()) if not turns.empty else None,
    }
    yearly = []
    for year, part in daily.groupby(daily["date"].dt.year):
        part_turn = part["turnover"].dropna()
        yearly.append(
            {
                "year": int(year),
                "avg_n_hold": _num(part["n_hold"].mean()),
                "avg_max_weight": _num(part["max_weight"].mean()),
                "avg_cash_ratio": _num(part["cash_ratio"].mean()),
                "avg_turnover": _num(part_turn.mean()) if not part_turn.empty else None,
                "n_days": int(part.shape[0]),
            }
        )
    return {
        "status": "已计算",
        "positions_file": positions_name,
        "summary": summary,
        "yearly": yearly,
        "note": "换手是股票权重的单边变化（L1/2），不含涨跌停、停牌和整手是否成交。",
    }, daily


def _first_existing(recorder, names: Sequence[str]):
    """按优先顺序读取第一个存在的 artifact，返回对象和实际文件名。"""
    for name in names:
        obj = _load_object(recorder, name)
        if obj is not None:
            return obj, name
    return None, None


def _try_model_type(path: Path) -> str:
    """尝试反序列化 params.pkl，只记录类型。失败不影响已经落盘的其余结果。"""
    if not path.is_file():
        return ""
    try:
        with path.open("rb") as handle:
            obj = pickle.load(handle)
        note = f"已反序列化，类型 {type(obj).__module__}.{type(obj).__name__}"
        del obj
        return note
    except Exception as exc:  # noqa: BLE001 — pickle 来自本机训练产物，失败要留在报告里
        return f"反序列化失败：{exc}"


def _ic_metrics(metrics: Dict[str, Any]) -> List[Dict[str, Any]]:
    """只摘名称里带 IC 的已记录指标，供训练/验证差距对照。"""
    rows = []
    for key, value in metrics.items():
        if "ic" not in str(key).lower():
            continue
        rows.append({"name": str(key), "value": _num(value) if _num(value) is not None else value})
    return rows


def _metrics_have_split(metrics: Sequence[Dict[str, Any]]) -> bool:
    """已记录指标里是否同时能看出 train/valid 与 test 的差别。"""
    names = " ".join(str(row.get("name", "")).lower() for row in metrics)
    has_train = "train" in names
    has_valid = "valid" in names
    return has_train or has_valid


def _layer(name: str, status: str, note: str) -> Dict[str, str]:
    """一层验证的状态。状态只有已计算、缺失、不可验证。"""
    return {"name": name, "status": status, "note": note}


def _write_json(path: Path, payload: Any) -> None:
    """写 JSON。NaN 已在上游收成 None。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _md_table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """生成 Markdown 表。"""
    head = "| " + " | ".join(headers) + " |"
    split = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join([head, split, *body])


def _render_md(report: Dict[str, Any]) -> str:
    """与 report.json 同一套数字的详细 Markdown。"""
    lines = [
        f"# 冻结验证报告 · {report.get('exp_name')}",
        "",
        f"- 状态：{report.get('status')}",
        f"- 说明：{report.get('status_reason')}",
        f"- recorder：`{report.get('recorder_id')}`",
        f"- 验证时间：{report.get('generated_at')}",
        "- Paper=NO，Live=NO，未重训，未重新预测。",
        "- Qlib 原 PortAna 不是交易资格。本次未重跑 T+1 账本。",
        f"- Forward 未被本任务修改：{report.get('forward', {}).get('untouched')}",
        f"- 预测冻结副本：{report.get('pred_frozen')}",
        "",
    ]
    anomaly = report.get("anomaly") or {}
    if anomaly:
        lines.extend(
            [
                "## 异常标记",
                "",
                f"- 状态：{anomaly.get('status')}",
                f"- 非通过标记：{anomaly.get('n_flags')}",
                f"- 源文件未改：{anomaly.get('source_unchanged')}",
                f"- 规则 sha256：{anomaly.get('rules_sha256')}",
                f"- 规则摘要：{anomaly.get('rules_profile')}",
                "- 模型表现异常不是数据错误。明细见 anomaly/anomaly_summary.md。",
                "",
            ]
        )
    lines.extend(["", "## 七层状态", ""])
    lines.append(
        _md_table(
            ["层", "状态", "说明"],
            [[row["name"], row["status"], row["note"]] for row in report.get("layers", [])],
        )
    )
    lines.extend(["", "## 产物清单", ""])
    art_rows = []
    for item in report.get("artifacts", []):
        digest = item.get("sha256") or ""
        art_rows.append(
            [
                item["name"],
                "是" if item.get("exists") else "否",
                str(item.get("size_bytes") or 0),
                (digest[:12] + "…") if digest else "—",
                item.get("load_note") or item.get("description") or "",
            ]
        )
    lines.append(_md_table(["文件", "存在", "字节", "sha256 前 12 位", "说明"], art_rows))
    lines.append("")
    lines.append("完整 sha256 见同目录 manifest.json。")
    alignment = report.get("alignment") or {}
    lines.extend(["", "## 对齐与切分", ""])
    for key, label in (
        ("pred_rows", "预测行数"),
        ("label_rows", "标签行数"),
        ("overlap_rows", "重叠且非空行数"),
        ("pred_only_rows", "只在预测中的键"),
        ("label_only_rows", "只在标签中的键"),
        ("duplicate_pred_index", "预测重复索引"),
        ("duplicate_label_index", "标签重复索引"),
        ("score_nan_ratio", "score NaN 比例"),
        ("label_nan_ratio", "label NaN 比例"),
        ("date_min", "起始日"),
        ("date_max", "结束日"),
        ("n_dates", "日期数"),
        ("n_instruments", "股票数"),
    ):
        value = alignment.get(key)
        if key.endswith("ratio"):
            value = _fmt_pct(value, 2)
        lines.append(f"- {label}：{value if value not in (None, '') else '—'}")
    segments = report.get("segments") or {}
    lines.append(f"- 官方 OOS：{segments.get('official_oos')}")
    lines.append(f"- 分段说明：{segments.get('note')}")
    for name in ("train", "valid", "test"):
        span = segments.get(name)
        if span:
            lines.append(f"- {name}：{span[0]} ~ {span[1]}")
    prediction = report.get("prediction") or {}
    lines.extend(["", "## 预测能力", "", prediction.get("note") or "", ""])
    if prediction.get("slices"):
        lines.append(
            _md_table(
                ["切分", "IC", "ICIR", "IC>0", "Rank IC", "Rank ICIR", "NW t", "滞后", "天数"],
                [
                    [
                        row["name"],
                        _fmt(row.get("ic_mean")),
                        _fmt(row.get("icir")),
                        _fmt_pct(row.get("ic_positive_ratio"), 1),
                        _fmt(row.get("rank_ic_mean")),
                        _fmt(row.get("rank_icir")),
                        _fmt(row.get("nw_t"), 2),
                        str(row.get("nw_lag") if row.get("nw_lag") is not None else "—"),
                        str(row.get("n_days")),
                    ]
                    for row in prediction["slices"]
                ],
            )
        )
        lines.append("")
    if prediction.get("yearly"):
        lines.append("### 分年")
        lines.append("")
        lines.append(
            _md_table(
                ["年", "IC", "ICIR", "IC>0", "Rank IC", "Rank ICIR", "天数"],
                [
                    [
                        str(row["year"]),
                        _fmt(row.get("ic_mean")),
                        _fmt(row.get("icir")),
                        _fmt_pct(row.get("ic_positive_ratio"), 1),
                        _fmt(row.get("rank_ic_mean")),
                        _fmt(row.get("rank_icir")),
                        str(row.get("n_days")),
                    ]
                    for row in prediction["yearly"]
                ],
            )
        )
        lines.append("")
    if prediction.get("monthly"):
        lines.append("### 分月")
        lines.append("")
        lines.append(
            _md_table(
                ["月", "IC", "Rank IC", "IC>0", "天数"],
                [
                    [
                        row["month"],
                        _fmt(row.get("ic_mean")),
                        _fmt(row.get("rank_ic_mean")),
                        _fmt_pct(row.get("ic_positive_ratio"), 1),
                        str(row.get("n_days")),
                    ]
                    for row in prediction["monthly"]
                ],
            )
        )
        lines.append("")
    if prediction.get("rolling"):
        lines.append("### 滚动 IC（全样本日度 IC 的滚动均值）")
        lines.append("")
        lines.append(
            _md_table(
                ["窗口", "窗口数", "均值", "最小", "最大", "最后", "均值为正的比例"],
                [
                    [
                        str(row["window"]),
                        str(row["n"]),
                        _fmt(row.get("mean")),
                        _fmt(row.get("min")),
                        _fmt(row.get("max")),
                        _fmt(row.get("last")),
                        _fmt_pct(row.get("positive_ratio"), 1),
                    ]
                    for row in prediction["rolling"]
                ],
            )
        )
        lines.append("")
    saved = report.get("saved_compare") or {}
    lines.append("### 与存档 IC 对照")
    lines.append("")
    lines.append("对照的是重算值减去存档值。存档不覆盖重算。")
    lines.append("")
    lines.append(
        _md_table(
            ["序列", "重叠天数", "相关系数", "均值差（重算-存档）"],
            [
                ["IC", str(saved.get("ic", {}).get("n", 0)), _fmt(saved.get("ic", {}).get("corr")), _fmt(saved.get("ic", {}).get("mean_diff"))],
                ["Rank IC", str(saved.get("ric", {}).get("n", 0)), _fmt(saved.get("ric", {}).get("corr")), _fmt(saved.get("ric", {}).get("mean_diff"))],
            ],
        )
    )
    ranking = report.get("ranking") or {}
    lines.extend(["", "## 排序能力", "", ranking.get("note") or _LABEL_NOTE, ""])
    for block in ranking.get("quantile_slices") or []:
        lines.append(f"### 五分组 · {block['name']} · 单调={block.get('monotonic')}")
        lines.append("")
        lines.append(
            _md_table(
                ["组", "平均标签", "相对全样本", "天数"],
                [
                    [row["q"], _fmt_pct(row.get("mean_label"), 3), _fmt_pct(row.get("excess"), 3), str(row.get("n_days"))]
                    for row in block.get("rows") or []
                ],
            )
        )
        lines.append("")
        lines.append(_LABEL_NOTE)
        lines.append("")
    if ranking.get("quantile_by_year"):
        lines.append("### 分年单调性")
        lines.append("")
        year_rows = []
        for block in ranking["quantile_by_year"]:
            means = {row["q"]: _fmt_pct(row.get("mean_label"), 3) for row in block.get("rows") or []}
            year_rows.append(
                [
                    str(block["year"]),
                    means.get("Q1", "—"),
                    means.get("Q2", "—"),
                    means.get("Q3", "—"),
                    means.get("Q4", "—"),
                    means.get("Q5", "—"),
                    "是" if block.get("monotonic") else "否",
                ]
            )
        lines.append(_md_table(["年", "Q1", "Q2", "Q3", "Q4", "Q5", "单调"], year_rows))
        lines.append("")
    if ranking.get("topk"):
        lines.append("### TopK")
        lines.append("")
        lines.append(
            _md_table(
                ["切分", "K", "平均标签", "相对全样本", "天数"],
                [
                    [
                        row["slice"],
                        str(row["k"]),
                        _fmt_pct(row.get("mean_label"), 3),
                        _fmt_pct(row.get("excess"), 3),
                        str(row.get("n_days")),
                    ]
                    for row in ranking["topk"]
                ],
            )
        )
        lines.append("")
        lines.append(_LABEL_NOTE)
        lines.append("")
    long_short = report.get("long_short") or {}
    lines.extend(["", "## 多头与多空", "", long_short.get("note") or "", ""])
    if long_short.get("slices"):
        lines.append(
            _md_table(
                ["切分", "多头 20%", "空头 20%", "多空", "天数"],
                [
                    [
                        row["name"],
                        _fmt_pct(row.get("long20"), 3),
                        _fmt_pct(row.get("short20"), 3),
                        _fmt_pct(row.get("long_short"), 3),
                        str(row.get("n_days")),
                    ]
                    for row in long_short["slices"]
                ],
            )
        )
        lines.append("")
    if long_short.get("by_year"):
        lines.append(
            _md_table(
                ["年", "多头 20%", "空头 20%", "多空", "天数"],
                [
                    [
                        str(row["year"]),
                        _fmt_pct(row.get("long20"), 3),
                        _fmt_pct(row.get("short20"), 3),
                        _fmt_pct(row.get("long_short"), 3),
                        str(row.get("n_days")),
                    ]
                    for row in long_short["by_year"]
                ],
            )
        )
        lines.append("")
    saved_ls = report.get("saved_long_short") or {}
    lines.append("存档 long_avg / long_short（若训练时没有打开多空分析，则为缺失）：")
    lines.append("")
    lines.append(
        _md_table(
            ["序列", "均值", "算术累计", "天数"],
            [
                ["long_avg_r", _fmt_pct(saved_ls.get("long_avg", {}).get("mean"), 3), _fmt_pct(saved_ls.get("long_avg", {}).get("sum"), 2), str(saved_ls.get("long_avg", {}).get("n", 0))],
                ["long_short_r", _fmt_pct(saved_ls.get("long_short", {}).get("mean"), 3), _fmt_pct(saved_ls.get("long_short", {}).get("sum"), 2), str(saved_ls.get("long_short", {}).get("n", 0))],
            ],
        )
    )
    portana = report.get("portana") or {}
    lines.extend(["", "## Qlib 原 PortAna", "", portana.get("note") or _PORTANA_NOTE, ""])
    lines.append(f"- 状态：{portana.get('status')}")
    lines.append(f"- report：{portana.get('report_file') or '缺失'}")
    lines.append(f"- port_analysis：{portana.get('port_analysis_file') or '缺失'}")
    lines.append(f"- 累计成本：{_fmt_pct(portana.get('cum_cost'), 2)}")
    lines.append(f"- 交易日：{portana.get('n_days')}")
    lines.append("")
    block_rows = []
    for key, title in (
        ("return", "组合收益"),
        ("benchmark", "基准"),
        ("excess_without_cost", "超额（无成本）"),
        ("excess_with_cost", "超额（含成本）"),
    ):
        block = (portana.get("blocks") or {}).get(key) or {}
        block_rows.append(
            [
                title,
                _fmt_pct(block.get("annualized_return"), 2),
                _fmt(block.get("information_ratio"), 3),
                _fmt_pct(block.get("max_drawdown"), 2),
                _fmt(block.get("mean"), 6),
                _fmt(block.get("std"), 6),
            ]
        )
    if any((portana.get("blocks") or {}).values()):
        lines.append(
            _md_table(
                ["序列", "年化", "信息比率", "最大回撤（算术累计）", "日均", "日波动"],
                block_rows,
            )
        )
        lines.append("")
    if portana.get("yearly"):
        lines.append(
            _md_table(
                ["年", "组合年化", "基准年化", "超额年化(无成本)", "超额年化(含成本)", "累计超额(含成本)", "累计成本", "天数"],
                [
                    [
                        str(row["year"]),
                        _fmt_pct(row.get("annualized_return"), 2),
                        _fmt_pct(row.get("annualized_bench"), 2),
                        _fmt_pct(row.get("annualized_excess_without_cost"), 2),
                        _fmt_pct(row.get("annualized_excess_with_cost"), 2),
                        _fmt_pct(row.get("cum_excess_with_cost"), 2),
                        _fmt_pct(row.get("cum_cost"), 2),
                        str(row.get("n_days")),
                    ]
                    for row in portana["yearly"]
                ],
            )
        )
        lines.append("")
    holdings = report.get("holdings") or {}
    lines.extend(["", "## 持仓行为", "", holdings.get("note") or "", ""])
    lines.append(f"- 状态：{holdings.get('status')}")
    lines.append(f"- 文件：{holdings.get('positions_file') or '缺失'}")
    summary = holdings.get("summary") or {}
    if summary:
        lines.append(f"- 天数：{summary.get('n_days')}")
        lines.append(f"- 平均持股数：{_fmt(summary.get('avg_n_hold'), 2)}")
        lines.append(f"- 持股数中位数 / 90 分位：{_fmt(summary.get('n_hold_p50'), 1)} / {_fmt(summary.get('n_hold_p90'), 1)}")
        lines.append(f"- 平均最大权重：{_fmt_pct(summary.get('avg_max_weight'), 2)}")
        lines.append(f"- 平均现金占比：{_fmt_pct(summary.get('avg_cash_ratio'), 2)}")
        lines.append(f"- 平均单边换手：{_fmt_pct(summary.get('avg_turnover'), 2)}")
        lines.append("")
    if holdings.get("yearly"):
        lines.append(
            _md_table(
                ["年", "平均持股", "平均最大权重", "平均现金占比", "平均换手", "天数"],
                [
                    [
                        str(row["year"]),
                        _fmt(row.get("avg_n_hold"), 2),
                        _fmt_pct(row.get("avg_max_weight"), 2),
                        _fmt_pct(row.get("avg_cash_ratio"), 2),
                        _fmt_pct(row.get("avg_turnover"), 2),
                        str(row.get("n_days")),
                    ]
                    for row in holdings["yearly"]
                ],
            )
        )
        lines.append("")
    lines.extend(["", "## 未执行与不可验证", ""])
    lines.append(
        _md_table(
            ["项目", "状态", "原因"],
            [[row["item"], row["status"], row["reason"]] for row in report.get("unverifiable") or []],
        )
    )
    lines.append("")
    return "\n".join(lines)


def _build_unverifiable(
    *,
    segments_readable: bool,
    split_metrics: bool,
    model_note: str,
) -> List[Dict[str, str]]:
    """固定列出本次明确不做或无法从冻结产物证明的项目。"""
    rows = [
        {
            "item": "同数据重预测",
            "status": "未执行",
            "reason": "本次只读已保存的 pred.pkl，不调用 model.predict，避免把新行情下的重算当成当时的预测。",
        },
        {
            "item": "PIT",
            "status": "不可验证",
            "reason": "冻结产物里没有可复算的财务时点审计，不能从 IC 反推 PIT 是否成立。",
        },
        {
            "item": "未来函数",
            "status": "不可验证",
            "reason": "未重放特征、标签、标准化的可用时间，不能仅凭 pred 与 label 排除未来信息。",
        },
        {
            "item": "行业、市值、流动性、牛熊",
            "status": "不可验证",
            "reason": "本次不做行情归因，也不把组合行业占比当成预测能力的证据。",
        },
        {
            "item": "10/21/42 日多周期",
            "status": "不可验证",
            "reason": "一个 Run 通常只保存一份 label.pkl，不能用同一份标签代替其他预测周期。",
        },
        {
            "item": "涨跌停、停牌、整手成交率",
            "status": "不可验证",
            "reason": "未重跑交易账本，持仓文件只反映当时回测引擎留下的仓位。",
        },
        {
            "item": "T+1 Open 交易账本",
            "status": "未执行",
            "reason": "本次不重跑 COST_V1，也不把 Qlib 原 PortAna 写成交易资格。",
        },
    ]
    if not segments_readable:
        rows.append(
            {
                "item": "官方 OOS 切分",
                "status": "不可验证",
                "reason": "recorder 参数里读不到 test 段的起止日期。报告仍给出全样本、去掉最新自然年和分年。",
            }
        )
    if not split_metrics:
        rows.append(
            {
                "item": "训练、验证、测试 IC 差距",
                "status": "不可验证",
                "reason": "recorder 没有分开保存 train/valid 的 IC。下面若列出指标，只是当时写入的汇总，不能当成三段对比。",
            }
        )
    if model_note and "失败" in model_note:
        rows.append({"item": "params.pkl 类型", "status": "不可验证", "reason": model_note})
    return rows


def run(exp_name: str, recorder_id: Optional[str], provider_uri: str, out_root: Path) -> Path:
    """执行一次只读验证，返回 report.json 路径。"""
    forward_before = snapshot_forward(_FORWARD_ROOT)
    qlib.init(provider_uri=provider_uri, region=REG_CN)
    recorder = _latest_recorder(exp_name, recorder_id)
    rid = _recorder_id(recorder)
    if not rid:
        raise RuntimeError("无法确定 recorder id")
    print(f"using experiment={exp_name!r} recorder={rid}", flush=True)
    root = _artifact_root(recorder)
    descriptions = {name: text for name, text in _ARTIFACT_SPECS}
    artifacts = []
    for name, _text in _ARTIFACT_SPECS:
        row = _stat_rel(root, name)
        row["description"] = descriptions[name]
        artifacts.append(row)

    try:
        params = recorder.list_params() or {}
    except Exception as exc:  # noqa: BLE001
        print(f"list_params failed: {exc}", flush=True)
        params = {}
    try:
        metrics = recorder.list_metrics() or {}
    except Exception as exc:  # noqa: BLE001
        print(f"list_metrics failed: {exc}", flush=True)
        metrics = {}
    segments = _extract_segments(params if isinstance(params, dict) else {})
    overlaps = _segment_overlaps(segments)
    test_span = segments.get("test")
    if overlaps:
        segment_note = "分段日期有重叠：" + "；".join(
            f"{item['a']}({item['a_range']}) 与 {item['b']}({item['b_range']})" for item in overlaps
        )
    elif segments:
        segment_note = "已读到的分段日期没有重叠。"
    else:
        segment_note = "recorder 参数里没有可解析的 train/valid/test 日期。"

    pred_obj = _load_object(recorder, "pred.pkl")
    label_obj = _load_object(recorder, "label.pkl")
    pred = _as_frame(pred_obj, "score")
    label = _as_frame(label_obj, "label")
    dup_pred = int(pred.index.duplicated().sum()) if pred is not None else 0
    dup_label = int(label.index.duplicated().sum()) if label is not None else 0
    if pred is not None and dup_pred:
        pred = pred[~pred.index.duplicated(keep="first")]
    if label is not None and dup_label:
        label = label[~label.index.duplicated(keep="first")]

    score_nan_ratio = None
    label_nan_ratio = None
    pred_rows = 0
    label_rows = 0
    if pred is not None and "score" in pred.columns:
        pred_rows = int(pred.shape[0])
        score_nan_ratio = _num(pred["score"].isna().mean()) if pred_rows else None
    if label is not None and "label" in label.columns:
        label_rows = int(label.shape[0])
        label_nan_ratio = _num(label["label"].isna().mean()) if label_rows else None

    pred_only = 0
    label_only = 0
    aligned = pd.DataFrame(columns=["score", "label"])
    if pred is not None and label is not None:
        pred_only = int(len(pred.index.difference(label.index)))
        label_only = int(len(label.index.difference(pred.index)))
        aligned = pred[["score"]].join(label[["label"]], how="inner").dropna()
    elif pred is not None:
        pred_only = pred_rows
    elif label is not None:
        label_only = label_rows

    date_min = date_max = None
    n_dates = n_instruments = 0
    latest_year = None
    if not aligned.empty:
        dates = aligned.index.get_level_values(0)
        date_min = str(pd.Timestamp(dates.min()).date())
        date_max = str(pd.Timestamp(dates.max()).date())
        n_dates = int(pd.Index(dates).nunique())
        n_instruments = int(pd.Index(aligned.index.get_level_values(1)).nunique())
        latest_year = int(pd.Timestamp(dates.max()).year)

    ic_df = q_df = top_df = ls_df = pd.DataFrame()
    if not aligned.empty:
        print(f"aligned rows={len(aligned)} dates={n_dates}", flush=True)
        ic_df, q_df, top_df, ls_df = _walk_days(aligned)

    prediction = _summarize_prediction(ic_df, test_span, latest_year)
    ranking = _summarize_ranking(q_df, top_df, test_span, latest_year)
    long_short = _summarize_long_short(ls_df, test_span, latest_year)
    if aligned.empty:
        prediction["status"] = "缺失"
        ranking["status"] = "缺失"
        long_short["status"] = "缺失"

    saved_ic = _series_from_artifact(_load_object(recorder, "sig_analysis/ic.pkl"))
    saved_ric = _series_from_artifact(_load_object(recorder, "sig_analysis/ric.pkl"))
    recomputed_ic = ic_df.set_index("date")["ic"] if not ic_df.empty else pd.Series(dtype=float)
    recomputed_ric = ic_df.set_index("date")["rank_ic"] if not ic_df.empty else pd.Series(dtype=float)
    saved_compare = {
        "ic": _compare_saved(recomputed_ic, saved_ic),
        "ric": _compare_saved(recomputed_ric, saved_ric),
    }
    saved_long = _saved_return_summary(_series_from_artifact(_load_object(recorder, "sig_analysis/long_avg_r.pkl")))
    saved_spread = _saved_return_summary(
        _series_from_artifact(_load_object(recorder, "sig_analysis/long_short_r.pkl"))
    )

    report_obj, report_name = _first_existing(
        recorder,
        (
            "portfolio_analysis/report_normal_1day.pkl",
            "portfolio_analysis/report_normal.pkl",
        ),
    )
    _port_obj, port_name = _first_existing(
        recorder,
        (
            "portfolio_analysis/port_analysis_1day.pkl",
            "portfolio_analysis/port_analysis.pkl",
        ),
    )
    positions_obj, positions_name = _first_existing(
        recorder,
        (
            "portfolio_analysis/positions_normal_1day.pkl",
            "portfolio_analysis/positions_normal.pkl",
        ),
    )
    portana = _summarize_portana(report_obj, port_name, report_name)
    holdings, holdings_daily = _summarize_holdings(positions_obj, positions_name)

    ic_metric_rows = _ic_metrics(metrics if isinstance(metrics, dict) else {})
    split_metrics = _metrics_have_split(ic_metric_rows)
    data_status = "已计算" if pred is not None and label is not None else "缺失"
    if pred is not None and label is not None and aligned.empty:
        data_status = "缺失"
    complete = not aligned.empty
    status = "验证完成" if complete else "验证不完整"
    if complete:
        status_reason = "pred 与 label 已对齐并完成重算。这不是交易资格，也不授权下一阶段。"
    elif pred is None or label is None:
        status_reason = "缺少 pred.pkl 或 label.pkl，预测与排序层无法重算。已尽量保留持仓与原回测摘录。"
    else:
        status_reason = "pred 与 label 没有可用的重叠样本，预测与排序层标为缺失。"

    safe = exp_name.replace("/", "_")
    out_dir = out_root / safe / rid
    out_dir.mkdir(parents=True, exist_ok=True)
    page = f"/verification_view.html?data=/data/verifications/{safe}/{rid}/report.json"
    positions_page = f"/positions_view.html?data=/data/{safe}_positions.json"

    stability_note = _concentration_note(prediction.get("yearly") or [])
    layers = [
        _layer("训练完整性", "已计算", "清点模型与产物文件。同数据重预测未执行。"),
        _layer("数据完整性", data_status, segment_note),
        _layer("预测能力", prediction.get("status") or "缺失", prediction.get("note") or ""),
        _layer("排序能力", ranking.get("status") or "缺失", _LABEL_NOTE),
        _layer("稳定性", prediction.get("status") or "缺失", stability_note),
        _layer("交易盈利（原回测）", portana.get("status") or "缺失", _PORTANA_NOTE),
        _layer("实际执行（行为）", holdings.get("status") or "缺失", holdings.get("note") or ""),
    ]
    unverifiable = _build_unverifiable(
        segments_readable=test_span is not None,
        split_metrics=split_metrics,
        model_note="",
    )
    forward_after = snapshot_forward(_FORWARD_ROOT)
    changed = _forward_changed(forward_before, forward_after)
    report: Dict[str, Any] = {
        "exp_name": exp_name,
        "recorder_id": rid,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "status_reason": status_reason,
        "paper": False,
        "live": False,
        "no_retrain": True,
        "no_repredict": True,
        "positions_view_url": positions_page,
        "layers": layers,
        "artifacts": artifacts,
        "recorded_ic_metrics": ic_metric_rows,
        "alignment": {
            "pred_rows": pred_rows,
            "label_rows": label_rows,
            "overlap_rows": int(aligned.shape[0]),
            "pred_only_rows": pred_only,
            "label_only_rows": label_only,
            "duplicate_pred_index": dup_pred,
            "duplicate_label_index": dup_label,
            "score_nan_ratio": score_nan_ratio,
            "label_nan_ratio": label_nan_ratio,
            "date_min": date_min,
            "date_max": date_max,
            "n_dates": n_dates,
            "n_instruments": n_instruments,
            "score_column": "score" if pred is not None else None,
            "label_column": "label" if label is not None else None,
        },
        "segments": {
            "train": list(segments["train"]) if "train" in segments else None,
            "valid": list(segments["valid"]) if "valid" in segments else None,
            "test": list(segments["test"]) if "test" in segments else None,
            "overlaps": overlaps,
            "official_oos": "可读" if test_span else "不可验证",
            "note": segment_note,
        },
        "prediction": prediction,
        "saved_compare": saved_compare,
        "ranking": ranking,
        "long_short": long_short,
        "saved_long_short": {"long_avg": saved_long, "long_short": saved_spread},
        "stability_note": stability_note,
        "portana": portana,
        "holdings": holdings,
        "unverifiable": unverifiable,
        "forward": {
            "untouched": len(changed) == 0,
            "changed_files": changed,
            "root_exists": forward_before.get("root_exists"),
        },
        "label_note": _LABEL_NOTE,
        "portana_note": _PORTANA_NOTE,
    }

    # 异常检测只读源文件。哈希在检测前后各取一次，确认没有回写 mlruns。
    source_paths: Dict[str, Optional[Path]] = {}
    if root is not None:
        source_paths["pred.pkl"] = root / "pred.pkl"
        source_paths["label.pkl"] = root / "label.pkl"
        if positions_name:
            source_paths[positions_name] = root / positions_name
    source_before = anomaly_screen._hash_map(source_paths)
    # TopK / label horizon 来自冻结 config；读不到就让异常模块用持仓回退
    run_config = _load_object(recorder, "config")
    if not isinstance(run_config, dict):
        run_config = None
    strategy_context = anomaly_screen.resolve_strategy_context(config=run_config, holdings=holdings)
    thresholds = anomaly_screen.resolve_thresholds(strategy_context)
    industry_path = anomaly_screen.pick_industry_path(
        _EXAMPLES / "console" / "data" / "ref" / "csi300_sw_l1_industry_intervals.parquet",
        _EXAMPLES,
    )
    anomaly_result = anomaly_screen.screen(
        pred=pred,
        label=label,
        ic_df=ic_df,
        prediction=prediction,
        ranking=ranking,
        holdings=holdings,
        holdings_daily=holdings_daily,
        positions=positions_obj,
        portana=portana,
        test_span=test_span,
        dup_pred=dup_pred,
        dup_label=dup_label,
        industry_path=industry_path,
        strategy_context=strategy_context,
        thresholds=thresholds,
    )
    report["anomaly"] = anomaly_screen.write_anomaly(out_dir, anomaly_result, source_before, source_paths)

    # 先落盘再反序列化模型。加载失败或进程异常时，其余结果仍然保留。
    _write_outputs(out_dir, report, pred, ic_df, q_df, top_df, ls_df, portana, holdings_daily, safe, rid)
    params_path = (root / "params.pkl") if root is not None else None
    model_note = _try_model_type(params_path) if params_path is not None else ""
    # 模型反序列化之后再对一次源文件。pred/label/持仓不应被这次验证改写。
    source_final = anomaly_screen._hash_map(source_paths)
    anomaly_page = report.get("anomaly")
    if isinstance(anomaly_page, dict):
        anomaly_page["source_sha256"] = source_final
        anomaly_page["source_unchanged"] = source_before == source_final
    if model_note:
        for item in report["artifacts"]:
            if item["name"] == "params.pkl":
                item["load_note"] = model_note
        report["unverifiable"] = _build_unverifiable(
            segments_readable=test_span is not None,
            split_metrics=split_metrics,
            model_note=model_note,
        )
        forward_final = snapshot_forward(_FORWARD_ROOT)
        changed_final = _forward_changed(forward_before, forward_final)
        report["forward"] = {
            "untouched": len(changed_final) == 0,
            "changed_files": changed_final,
            "root_exists": forward_before.get("root_exists"),
        }
        _write_json(out_dir / "report.json", report)
        (out_dir / "REPORT.md").write_text(_render_md(report), encoding="utf-8")
    else:
        _write_json(out_dir / "report.json", report)
        (out_dir / "REPORT.md").write_text(_render_md(report), encoding="utf-8")
    print(f"VERIFY_PAGE={page}", flush=True)
    print(f"status={status}", flush=True)
    return out_dir / "report.json"


def _write_outputs(
    out_dir: Path,
    report: Dict[str, Any],
    pred: Optional[pd.DataFrame],
    ic_df: pd.DataFrame,
    q_df: pd.DataFrame,
    top_df: pd.DataFrame,
    ls_df: pd.DataFrame,
    portana: Dict[str, Any],
    holdings_daily: pd.DataFrame,
    safe: str,
    rid: str,
) -> None:
    """写 manifest、明细 CSV、report.json 和 REPORT.md。不写回 mlruns。"""
    prediction_dir = out_dir / "prediction"
    portfolio_dir = out_dir / "portfolio"
    prediction_dir.mkdir(parents=True, exist_ok=True)
    portfolio_dir.mkdir(parents=True, exist_ok=True)
    frozen_note = "没有可冻结的预测"
    if pred is not None and not pred.empty:
        try:
            # 冻结副本只放在验证目录，避免改写实验 artifact
            pred.to_parquet(out_dir / "pred_frozen.parquet")
            frozen_note = "已写入 pred_frozen.parquet"
        except Exception as exc:  # noqa: BLE001 — 缺 parquet 引擎时仍保留报告
            frozen_note = f"parquet 写入失败：{exc}"
            print(frozen_note, flush=True)
    report["pred_frozen"] = frozen_note
    if not ic_df.empty:
        ic_df.to_csv(prediction_dir / "ic_daily.csv", index=False)
        pd.DataFrame(report["prediction"].get("yearly") or []).to_csv(prediction_dir / "yearly_ic.csv", index=False)
        pd.DataFrame(report["prediction"].get("monthly") or []).to_csv(prediction_dir / "monthly_ic.csv", index=False)
        pd.DataFrame(report["prediction"].get("rolling") or []).to_csv(prediction_dir / "rolling_ic.csv", index=False)
    if not q_df.empty:
        q_df.to_csv(prediction_dir / "quantile_return.csv", index=False)
    if not top_df.empty:
        top_df.to_csv(prediction_dir / "topk_return.csv", index=False)
    if not ls_df.empty:
        ls_df.to_csv(prediction_dir / "long_short.csv", index=False)
    if portana.get("yearly"):
        pd.DataFrame(portana["yearly"]).to_csv(portfolio_dir / "portana_yearly.csv", index=False)
    if not holdings_daily.empty:
        holdings_daily.to_csv(portfolio_dir / "holdings_daily.csv", index=False)
    manifest = {
        "exp_name": report["exp_name"],
        "recorder_id": rid,
        "prediction_timestamp": report["generated_at"],
        "note": "prediction_timestamp 是本次验证时间，不是训练完成时间。",
        "artifacts": report["artifacts"],
        "alignment": report["alignment"],
        "forward": report["forward"],
        "paper": False,
        "live": False,
    }
    _write_json(out_dir / "manifest.json", manifest)
    _write_json(out_dir / "report.json", report)
    (out_dir / "REPORT.md").write_text(_render_md(report), encoding="utf-8")
    pointer = {
        "exp_name": report["exp_name"],
        "recorder_id": rid,
        "report_url": f"/data/verifications/{safe}/{rid}/report.json",
        "page": f"/verification_view.html?data=/data/verifications/{safe}/{rid}/report.json",
    }
    _write_json(out_dir.parent / "latest.json", pointer)


def main() -> None:
    """入口。报告写成功则退出码 0，即使状态是验证不完整。"""
    args = parse_args()
    out_root = Path(args.out_dir) if args.out_dir else _DEFAULT_OUT
    try:
        path = run(args.exp_name, args.recorder_id, args.provider_uri, out_root)
    except Exception:
        traceback.print_exc()
        raise SystemExit(1) from None
    print(f"wrote {path}", flush=True)


if __name__ == "__main__":
    main()
