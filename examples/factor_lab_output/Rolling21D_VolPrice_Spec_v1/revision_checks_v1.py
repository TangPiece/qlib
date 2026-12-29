"""
Rolling21D_VolPrice_Spec_v1_Revision —— 规格修订只读核验。

覆盖（均为只读；不训练、不计算 IC/RankIC、不分层、不回测、不填补）：
1. 特征窗口审计：用 Qlib 表达式自身的 get_extended_window_size 证明每个特征只用 T-20..T、不用未来数据。
2. 完整 21 日窗口规则：Qlib 原生 ExpressionDFilter（可直接写进 workflow yaml 的 instruments.filter_pipe）
   与 pandas 手算样本集逐行对账。
3. 缺失原因分类：窗口内「有行但 NaN（疑似停牌）」与「无行情行（数据源缺失 / 上市前 / 退市后）」分开计数。
4. 时间切分边界：由交易日历计算 train / valid / OOS 的信号日与标签日边界，校验相邻段标签区间不重叠。
5. 特征可计算性：严格样本上 NaN / Inf 比例与分位数（描述统计，不涉及收益）。
结果写入 REVISION_CHECKS.json。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/revision_checks_v1.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")))

PROVIDER = "~/.qlib/qlib_data/cn_data"
MARKET = "csi300"
IS_START, IS_END = "2017-01-03", "2022-12-30"
VALID_START = "2022-01-04"  # 验证段 = IS 最后一个自然年的首个交易日起
OOS_START = "2023-01-03"
H = 21
WIN = 21
LABEL_EXPR = "Ref($close, -21) / Ref($open, -1) - 1"

# 实验 A / B 主样本共同的必要行情字段：窗口 T-20..T 内每天都必须有效
REQUIRED_FIELDS = ["$open", "$high", "$low", "$close", "$volume", "$amount", "$vwap"]
# 7 个字段各自 21 日有效计数之和 = 147 等价于「每个字段 21 天全有效」（单项上限 21）
STRICT_RULE = "(" + " + ".join("Count(%s, %d)" % (f, WIN) for f in REQUIRED_FIELDS) + ") >= %d" % (
    WIN * len(REQUIRED_FIELDS)
)
VALID_DAYS_EXPR = "Count($close, %d)" % WIN  # valid_days_21d 诊断字段（不进模型）

# 实验 A 特征（A1 成交规模 / A2 成交行为变化 / A3 价格与成交结合）
FEATURES_A = {
    # A1
    "AMT_SUM21": "Sum($amount, 21)",
    "AMT_MEAN21": "Mean($amount, 21)",
    "AMT_STD21": "Std($amount, 21)",
    "AMT_MAX21": "Max($amount, 21)",
    "VOL_SUM21": "Sum($volume, 21)",
    "VOL_MEAN21": "Mean($volume, 21)",
    # A2
    "AMT_RATIO_5_21": "Mean($amount, 5) / Mean($amount, 21)",
    "VOL_RATIO_5_21": "Mean($volume, 5) / Mean($volume, 21)",
    "AMT_TREND21": "Slope(Log($amount), 21)",
    "VOL_TREND21": "Slope(Log($volume), 21)",
    # A3：日收益需要前一日收盘，故收益类窗口取 20 个日收益（T-19..T，只用 T-20..T 的收盘价）
    "RET21": "$close / Ref($close, 20) - 1",
    "VOLATILITY21": "Std($close / Ref($close, 1) - 1, 20)",
    "VWAP_DEV21": "$close / (Sum($vwap * $volume, 21) / Sum($volume, 21)) - 1",
    "AMT_RET_CORR21": "Corr($amount, $close / Ref($close, 1) - 1, 20)",
}

# 实验 B：21 天 × 6 字段，逐日值按 T 日同字段归一（价格除以 T 日收盘价，量额除以 T 日自身）
B_FIELDS = ["open", "high", "low", "close", "volume", "amount"]


def b_expr(field: str, lag: int) -> str:
    """实验 B 单元格表达式：第 lag 天前的字段值相对 T 日基准的比值。"""
    base = "$close" if field in ("open", "high", "low", "close") else "$%s" % field
    cur = "$%s" % field if lag == 0 else "Ref($%s, %d)" % (field, lag)
    return "%s / %s" % (cur, base)


# 列顺序：字段主序、滞后从 20 到 0（最旧在前），供 MTSDatasetH(input_size=6) reshape(6, 21).T 得到 21×6
FEATURES_B = {"%s_L%02d" % (f.upper(), lag): b_expr(f, lag) for f in B_FIELDS for lag in range(WIN - 1, -1, -1)}


def window_audit(exprs: dict) -> dict:
    """用 Qlib 表达式的扩展窗口证明特征只用 T-20..T（左扩展 ≤ 20，右扩展 = 0）。"""
    from qlib.data.data import ExpressionD

    rows = {}
    for name, e in exprs.items():
        lft, rght = ExpressionD.get_expression_instance(e).get_extended_window_size()
        rows[name] = {"expr": e, "left": int(lft), "right": int(rght), "pass": bool(lft <= WIN - 1 and rght == 0)}
    return rows


def segment_bounds(cal: pd.DatetimeIndex) -> dict:
    """按「前段最后信号日的标签结束日 < 后段首个信号日」计算各段边界（交易日下标运算）。"""
    pos = {d: i for i, d in enumerate(cal)}

    def first_on_or_after(d: str) -> int:
        return int(np.searchsorted(cal.values, np.datetime64(pd.Timestamp(d))))

    i_train0 = first_on_or_after(IS_START)
    i_valid0 = first_on_or_after(VALID_START)
    i_oos0 = first_on_or_after(OOS_START)
    # 标签结束日 = 信号日 + 21；要求 i_last + 21 < i_next0  =>  i_last = i_next0 - 22
    i_train1 = i_valid0 - (H + 1)
    i_valid1 = i_oos0 - (H + 1)
    i_oos1_label = len(cal) - 1 - H  # 标签已成熟的最后信号日
    segs = {
        "train": (i_train0, i_train1),
        "valid": (i_valid0, i_valid1),
        "oos": (i_oos0, i_oos1_label),
    }
    out = {}
    for k, (a, b) in segs.items():
        out[k] = {
            "first_signal": str(cal[a].date()),
            "last_signal": str(cal[b].date()),
            "n_signal_days": int(b - a + 1),
            "first_label_start": str(cal[a + 1].date()),
            "last_label_end": str(cal[b + H].date()),
        }
    out["oos"]["predict_until"] = str(cal[-1].date())
    out["oos"]["note"] = "OOS 末 21 个信号日标签未成熟，可预测但不进评价"
    checks = {
        "train_label_end_lt_valid_first_signal": cal[i_train1 + H] < cal[i_valid0],
        "valid_label_end_lt_oos_first_signal": cal[i_valid1 + H] < cal[i_oos0],
        "valid_label_end_within_IS": cal[i_valid1 + H] <= pd.Timestamp(IS_END),
        "purged_signal_days_train_valid": int(i_valid0 - i_train1 - 1),
        "purged_signal_days_valid_oos": int(i_oos0 - i_valid1 - 1),
    }
    out["checks"] = {k: (bool(v) if isinstance(v, (bool, np.bool_)) else v) for k, v in checks.items()}
    out["rule"] = "前段最后信号日 T 的标签区间 [T+1, T+21]，其结束日 T+21 必须早于后段首个信号日；按交易日历下标计算"
    return out


def missing_causes(pit: pd.DataFrame, cal: pd.DatetimeIndex, start_fetch: str, end: str) -> dict:
    """PIT 样本中不满足完整窗口的原因分类（窗口 T-20..T）。"""
    from qlib.data import D

    members = list(pit.columns)
    raw = D.features(members, ["$close"], start_time=start_fetch, end_time=end, freq="day")
    s = raw.iloc[:, 0]
    s.index = s.index.set_names(["asset", "date"])
    wide = s.unstack("asset")
    has_row = pd.DataFrame(True, index=wide.index, columns=wide.columns)
    full_cal = cal[(cal >= pd.Timestamp(start_fetch)) & (cal <= pd.Timestamp(end))]
    wide = wide.reindex(index=full_cal, columns=members)
    has_row = has_row.reindex(index=full_cal, columns=members).fillna(False).astype(bool)
    nan_with_row = (has_row & wide.isna()).astype(int)
    no_row = (~has_row).astype(int)
    nan_cnt = nan_with_row.rolling(WIN, min_periods=1).sum().reindex(pit.index)
    norow_cnt = no_row.rolling(WIN, min_periods=1).sum().reindex(pit.index)
    m = pit.to_numpy()
    a = nan_cnt.to_numpy()[m]
    b = norow_cnt.to_numpy()[m]
    t_nan = nan_with_row.reindex(pit.index).to_numpy()[m]
    t_norow = no_row.reindex(pit.index).to_numpy()[m]
    incomplete = (a > 0) | (b > 0)
    return {
        "pit_cells": int(m.sum()),
        "complete_window_close_only": int((~incomplete).sum()),
        "incomplete": int(incomplete.sum()),
        "only_nan_with_row_suspension_like": int(((a > 0) & (b == 0)).sum()),
        "only_no_row_data_source_missing": int(((a == 0) & (b > 0)).sum()),
        "both": int(((a > 0) & (b > 0)).sum()),
        "T_day_itself_nan_with_row": int(t_nan.sum()),
        "T_day_itself_no_row": int(t_norow.sum()),
        "definition": {
            "nan_with_row": "数据文件区间内、该日有行但 $close 为 NaN：疑似停牌（无外部停牌清单，UNVERIFIED）",
            "no_row": "该日不在该股数据文件区间内：上市前 / 退市后 / 数据源缺口",
        },
    }


def describe(df: pd.DataFrame) -> dict:
    """逐列 NaN / Inf 比例与分位数。"""
    out = {}
    for c in df.columns:
        v = df[c].to_numpy(dtype=float)
        fin = np.isfinite(v)
        rec = {"nan_ratio": float(np.isnan(v).mean()), "inf_ratio": float(np.isinf(v).mean())}
        if fin.any():
            p = np.percentile(v[fin], [1, 50, 99])
            rec.update({"p01": float(p[0]), "p50": float(p[1]), "p99": float(p[2])})
        out[c] = rec
    return out


def main() -> None:
    import qlib
    from qlib.config import REG_CN
    from qlib.data import D
    from qlib.data.filter import ExpressionDFilter

    import qlib_bridge as qb

    qlib.init(provider_uri=PROVIDER, region=REG_CN)
    cal = pd.DatetimeIndex(D.calendar(freq="day"))
    end = str(cal[-1].date())

    res: dict = {
        "package": "Rolling21D_VolPrice_Spec_v1_Revision",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "只读规格核验；未训练、未计算 IC/RankIC、未分层、未回测、无填补",
        "strict_rule_expression": STRICT_RULE,
    }

    # 1. 特征窗口审计
    audit_a = window_audit(FEATURES_A)
    audit_b = window_audit(FEATURES_B)
    audit_aux = window_audit({"VALID_DAYS_21D": VALID_DAYS_EXPR})
    lab_l, lab_r = (
        __import__("qlib.data.data", fromlist=["ExpressionD"])
        .ExpressionD.get_expression_instance(LABEL_EXPR)
        .get_extended_window_size()
    )
    res["window_audit"] = {
        "A": audit_a,
        "B_summary": {
            "n_features": len(audit_b),
            "max_left": max(r["left"] for r in audit_b.values()),
            "max_right": max(r["right"] for r in audit_b.values()),
            "all_pass": all(r["pass"] for r in audit_b.values()),
            "column_order": list(FEATURES_B)[:3] + ["..."] + list(FEATURES_B)[-3:],
        },
        "aux": audit_aux,
        "label": {"expr": LABEL_EXPR, "left": int(lab_l), "right": int(lab_r)},
        "all_pass": all(r["pass"] for r in audit_a.values()) and all(r["pass"] for r in audit_b.values()),
    }

    # 2. 完整窗口规则：Qlib 原生过滤器 vs pandas 手算
    pit = qb.load_point_in_time_mask(MARKET, IS_START, end)
    native_inst = D.instruments(MARKET, filter_pipe=[ExpressionDFilter(rule_expression=STRICT_RULE)])
    native = D.features(native_inst, ["$close", LABEL_EXPR], start_time=IS_START, end_time=end, freq="day")
    native.columns = ["close", "label"]
    native_idx = native.swaplevel().sort_index().index.set_names(["date", "asset"])

    count_fields = ["Count(%s, %d)" % (f, WIN) for f in REQUIRED_FIELDS]
    plain = D.features(D.instruments(MARKET), count_fields + [LABEL_EXPR], start_time=IS_START, end_time=end, freq="day")
    plain.columns = [f.lstrip("$") for f in REQUIRED_FIELDS] + ["label"]
    plain = plain.swaplevel().sort_index()
    plain.index = plain.index.set_names(["date", "asset"])
    manual_mask = (plain[[f.lstrip("$") for f in REQUIRED_FIELDS]] >= WIN).all(axis=1)
    manual_idx = plain.index[manual_mask.to_numpy()]
    only_native = native_idx.difference(manual_idx)
    only_manual = manual_idx.difference(native_idx)
    res["strict_window_parity"] = {
        "native_filter_rows": int(len(native_idx)),
        "manual_rows": int(len(manual_idx)),
        "only_in_native": int(len(only_native)),
        "only_in_manual": int(len(only_manual)),
        "pass": bool(len(only_native) == 0 and len(only_manual) == 0),
        "instruments_config_for_yaml": native_inst,
    }

    # 3. 缺失原因分类（IS / OOS 分开）
    fetch_start = qb.extend_start(IS_START, WIN + 5)
    res["missing_causes"] = {
        "is": missing_causes(pit.loc[:IS_END], cal, fetch_start, end),
        "oos": missing_causes(pit.loc[OOS_START:], cal, fetch_start, end),
    }

    # 标签缺失原因（严格样本内）
    lab_parts = D.features(
        native_inst, ["Ref($open, -1)", "Ref($close, -21)"], start_time=IS_START, end_time=end, freq="day"
    )
    lab_parts.columns = ["open_t1", "close_t21"]
    lab_parts = lab_parts.swaplevel().sort_index()
    lab_parts.index = lab_parts.index.set_names(["date", "asset"])

    # 4. 时间切分边界
    bounds = segment_bounds(cal)
    res["split_bounds"] = bounds

    def seg_mask(idx: pd.MultiIndex, a: str, b: str) -> np.ndarray:
        d = idx.get_level_values("date")
        return (d >= pd.Timestamp(a)) & (d <= pd.Timestamp(b))

    native_s = native.swaplevel().sort_index()
    native_s.index = native_s.index.set_names(["date", "asset"])
    seg_counts = {}
    for k in ("train", "valid", "oos"):
        a, b = bounds[k]["first_signal"], bounds[k]["last_signal"]
        pm = pit.loc[a:b]
        sm = seg_mask(native_s.index, a, b)
        lab = native_s["label"].to_numpy(dtype=float)[sm]
        lp = lab_parts.loc[sm]
        seg_counts[k] = {
            "pit_rows": int(pm.to_numpy().sum()),
            "strict_window_rows": int(sm.sum()),
            "strict_window_ratio": float(sm.sum() / pm.to_numpy().sum()),
            "strict_and_label_valid": int(np.isfinite(lab).sum()),
            "label_missing_t1_open": int(lp["open_t1"].isna().sum()),
            "label_missing_t21_close": int(lp["close_t21"].isna().sum()),
            "per_date_strict_label_valid_mean": float(
                pd.Series(np.isfinite(lab), index=native_s.index[sm]).groupby(level="date").sum().mean()
            ),
            "per_date_strict_label_valid_min": int(
                pd.Series(np.isfinite(lab), index=native_s.index[sm]).groupby(level="date").sum().min()
            ),
        }
    res["segment_sample_counts"] = seg_counts

    # 5. 特征可计算性（严格样本，IS ∪ OOS）
    fa = D.features(native_inst, list(FEATURES_A.values()), start_time=IS_START, end_time=end, freq="day")
    fa.columns = list(FEATURES_A)
    fb = D.features(native_inst, list(FEATURES_B.values()), start_time=IS_START, end_time=end, freq="day")
    fb.columns = list(FEATURES_B)
    b_desc = describe(fb)
    res["feature_computability"] = {
        "A": describe(fa),
        "A_rows": int(len(fa)),
        "A_sum_vs_mean_rank_identical": {
            "AMT": bool(np.allclose(fa["AMT_SUM21"], fa["AMT_MEAN21"] * WIN, rtol=1e-4, equal_nan=True)),
            "VOL": bool(np.allclose(fa["VOL_SUM21"], fa["VOL_MEAN21"] * WIN, rtol=1e-4, equal_nan=True)),
        },
        "B_rows": int(len(fb)),
        "B_total_nan_cells": int(fb.isna().to_numpy().sum()),
        "B_total_inf_cells": int(np.isinf(fb.to_numpy(dtype=float)).sum()),
        "B_max_nan_ratio": max(v["nan_ratio"] for v in b_desc.values()),
        "B_examples": {k: b_desc[k] for k in ("CLOSE_L20", "CLOSE_L00", "VOLUME_L20", "AMOUNT_L20")},
    }

    path = OUT_DIR / "REVISION_CHECKS.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    summary = {
        "window_audit_all_pass": res["window_audit"]["all_pass"],
        "strict_window_parity": {k: v for k, v in res["strict_window_parity"].items() if k != "instruments_config_for_yaml"},
        "split_checks": bounds["checks"],
        "segment_sample_counts": seg_counts,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    print("written:", path)


if __name__ == "__main__":
    main()
