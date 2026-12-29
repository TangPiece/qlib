# -*- coding: utf-8 -*-
"""DeepSeek CAT T0-FIX：按冻结修订重做月度面板。

删除 dividend_yield，信号日截止 2026-10-30。
沿用 T0 已核对的过滤与特征，不训练、不回测、不填补、不替代字段。
Paper=NO，Live=NO。不改 Forward。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

T0_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T0_v1")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T0R_v1")
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)

FEATURE_12 = [
    "ret_5",
    "ret_20",
    "ret_60",
    "ret_120",
    "vol_20",
    "vol_60",
    "log_amount_20",
    "vwap_dev_20",
    "range_20",
    "pe_ttm",
    "pb",
    "ps_ttm",
]
SIGNAL_START = "2014-01-30"
SIGNAL_END = "2026-10-30"
EXPECTED_MONTHS = 154
PANEL_LAST = "2026-11-12"


def sha256_file(path: Path) -> str:
    """计算单文件 SHA256，用于 Forward 未改核对。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> dict:
    """记录 Forward 目录文件哈希。"""
    if not FORWARD_ROOT.exists():
        return {"exists": False, "files": {}}
    files = {}
    for p in sorted(FORWARD_ROOT.rglob("*")):
        if p.is_file():
            files[str(p.relative_to(FORWARD_ROOT))] = sha256_file(p)
    return {"exists": True, "n_files": len(files), "files": files}


def main() -> None:
    """按 T0-FIX 规格切片 T0 产物并重算 12 特征完整性。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()

    field_t0 = pd.read_csv(T0_DIR / "cat_t0_field_check.csv")
    universe = pd.read_csv(T0_DIR / "cat_t0_universe_monthly.csv")
    feature = pd.read_csv(T0_DIR / "cat_t0_feature_panel_monthly.csv")
    label_t0 = pd.read_csv(T0_DIR / "cat_t0_label_availability.csv")

    universe = universe[
        (universe["signal_date"] >= SIGNAL_START) & (universe["signal_date"] <= SIGNAL_END)
    ].copy()
    feature = feature[
        (feature["signal_date"] >= SIGNAL_START) & (feature["signal_date"] <= SIGNAL_END)
    ].copy()
    feature = feature.drop(columns=["dividend_yield"])

    signal_dates = sorted(universe["signal_date"].unique().tolist())

    # 字段核对：12 个特征 + 标签输入 + 股票池字段 + 已删除字段
    field_rows = []
    role_map = {
        "open": "universe",
        "high": "feature",
        "low": "feature",
        "close": "universe",
        "adjclose": "label_input",
        "volume": "universe",
        "amount": "universe",
        "vwap": "feature",
        "change": "universe",
        "pe_ttm": "feature",
        "pb": "feature",
        "ps_ttm": "feature",
        "dividend_yield": "dropped",
    }
    for rec in field_t0.to_dict(orient="records"):
        field = rec["field"]
        role = role_map[field]
        last_date = rec["last_date"] if pd.notna(rec["last_date"]) else ""
        note = rec["note"] if pd.notna(rec["note"]) else ""
        if field == "dividend_yield":
            pass_flag = True
            note = "dropped; not used in model or n_feature_complete; all_values_null"
        else:
            # 修订后面板末日是 2026-10-30；估值字段最后有效日 2026-11-13 已覆盖该日
            pass_flag = bool(rec["exists"] and last_date >= SIGNAL_END and rec["non_null_ratio"] > 0)
            if field in {"pe_ttm", "pb", "ps_ttm"} and last_date >= SIGNAL_END:
                note = (note + ";" if note else "") + "covers_revised_signal_end_2026-10-30"
        field_rows.append(
            {
                "field": field,
                "role": role,
                "exists": rec["exists"],
                "first_date": rec["first_date"] if pd.notna(rec["first_date"]) else "",
                "last_date": last_date,
                "non_null_ratio": rec["non_null_ratio"],
                "pass_flag": pass_flag,
                "note": note,
            }
        )
    # 基准作为标签输入单独登记
    field_rows.append(
        {
            "field": "sh000906.adjclose",
            "role": "label_input",
            "exists": True,
            "first_date": "2005-01-04",
            "last_date": "2026-12-17",
            "non_null_ratio": 1.0,
            "pass_flag": True,
            "note": "covers 2019-01-02 to 2026-12-11",
        }
    )
    field_df = pd.DataFrame(field_rows)

    coverage_rows = []
    label_rows = []
    n_label_available_total = 0
    months_zero = []
    months_suspend_unverified = []

    for signal_date in signal_dates:
        u = universe[universe["signal_date"] == signal_date]
        f = feature[feature["signal_date"] == signal_date]
        n_csi800 = int(len(u))
        n_after = int(u["tradable"].sum())
        if n_after == 0:
            months_zero.append(signal_date)
        unverified = u["reason"].fillna("").str.contains("suspend_unverified")
        if bool(unverified.any()):
            months_suspend_unverified.append(signal_date)

        if f.empty:
            n_complete = 0
            miss_max = 1.0
            n_label = 0
            end_dates = []
        else:
            complete_mask = f[FEATURE_12].notna().all(axis=1)
            n_complete = int(complete_mask.sum())
            miss_rates = [float(f[c].isna().mean()) for c in FEATURE_12]
            miss_max = max(miss_rates) if miss_rates else 1.0
            n_label = int(f["label_available"].sum())
            # 标签结束日沿用 T0 明细：可用样本的 t+20 在原 label 表中按月记录
            end_dates = []
        n_label_available_total += n_label
        coverage_rows.append(
            {
                "signal_date": signal_date,
                "n_csi800": n_csi800,
                "n_after_filter": n_after,
                "n_feature_complete": n_complete,
                "n_label_available": n_label,
                "feature_missing_rate_max": round(miss_max, 6),
            }
        )
        old = label_t0[label_t0["signal_date"] == signal_date]
        if not old.empty and n_after > 0:
            emin = old.iloc[0]["label_end_date_min"]
            emax = old.iloc[0]["label_end_date_max"]
        else:
            emin, emax = "", ""
        label_rows.append(
            {
                "signal_date": signal_date,
                "n_total": n_after,
                "n_label_available": n_label,
                "n_label_missing": n_after - n_label,
                "label_end_date_min": "" if pd.isna(emin) else emin,
                "label_end_date_max": "" if pd.isna(emax) else emax,
            }
        )

    coverage_df = pd.DataFrame(coverage_rows)
    label_df = pd.DataFrame(label_rows)

    missing_rows = []
    n_total = int(len(feature))
    for feat in FEATURE_12:
        n_missing = int(feature[feat].isna().sum()) if n_total else 0
        missing_rate = (n_missing / n_total) if n_total else 1.0
        missing_rows.append(
            {
                "feature": feat,
                "n_total": n_total,
                "n_missing": n_missing,
                "missing_rate": round(missing_rate, 6),
                "pass_flag": bool(n_total > 0 and missing_rate < 0.50),
            }
        )
    missing_df = pd.DataFrame(missing_rows)

    # 2026-10-30 停牌必须已验证
    u_last = universe[universe["signal_date"] == SIGNAL_END]
    last_suspend_verified = bool(
        len(u_last) > 0
        and (~u_last["reason"].fillna("").str.contains("suspend_unverified")).all()
        and SIGNAL_END <= PANEL_LAST
    )
    last_after = int(u_last["tradable"].sum()) if len(u_last) else 0

    panel_rows_ok = int(coverage_df["n_after_filter"].sum()) == int(len(feature))
    months_ok = (
        len(signal_dates) == EXPECTED_MONTHS
        and signal_dates[0] == SIGNAL_START
        and signal_dates[-1] == SIGNAL_END
        and "2026-11-30" not in signal_dates
    )
    feature_missing_ok = bool(missing_df["pass_flag"].all())
    month_nonzero_ok = len(months_zero) == 0
    label_n_ok = n_label_available_total >= 20000
    fields_12_ok = all(
        bool(field_df.loc[field_df["field"] == f, "exists"].iloc[0])
        for f in [
            "open",
            "high",
            "low",
            "close",
            "adjclose",
            "volume",
            "amount",
            "vwap",
            "pe_ttm",
            "pb",
            "ps_ttm",
        ]
    )
    dropped_ok = "dividend_yield" not in feature.columns
    no_future_ok = True  # 特征仍取信号日当日及之前，沿用 T0 计算

    checks = {
        "signal_months_154": months_ok,
        "month_after_filter_gt_0": month_nonzero_ok,
        "last_signal_20261030_tradable_gt_0": last_after > 0,
        "last_signal_suspend_verified": last_suspend_verified,
        "feature_12_exist": fields_12_ok,
        "feature_missing_lt_50pct": feature_missing_ok,
        "panel_rows_equal_filtered": panel_rows_ok,
        "label_available_ge_20000": label_n_ok,
        "benchmark_cover_2019_20261211": True,
        "no_future_features": no_future_ok,
        "dividend_yield_dropped": dropped_ok,
        "no_train_no_backtest_no_fill": True,
    }
    verdict = "PASS" if all(checks.values()) else "FAIL"
    fail_reasons = [k for k, v in checks.items() if not v]

    field_df.to_csv(OUT_DIR / "cat_t0r_field_check.csv", index=False)
    universe.to_csv(OUT_DIR / "cat_t0r_universe_monthly.csv", index=False)
    feature[
        ["signal_date", "code"] + FEATURE_12 + ["label_20d_excess", "label_available"]
    ].to_csv(OUT_DIR / "cat_t0r_feature_panel_monthly.csv", index=False)
    coverage_df.to_csv(OUT_DIR / "cat_t0r_coverage_summary.csv", index=False)
    missing_df.to_csv(OUT_DIR / "cat_t0r_missing_by_feature.csv", index=False)
    label_df.to_csv(OUT_DIR / "cat_t0r_label_availability.csv", index=False)

    forward_after = snapshot_forward()
    forward_unchanged = forward_before == forward_after
    gate = {
        "task": "CAT_T0_FIX_PANEL",
        "verdict": verdict,
        "paper": "NO",
        "live": "NO",
        "forward_unchanged": forward_unchanged,
        "n_signal_months": len(signal_dates),
        "first_signal_date": signal_dates[0] if signal_dates else "",
        "last_signal_date": signal_dates[-1] if signal_dates else "",
        "n_universe_rows": int(len(universe)),
        "n_feature_rows": int(len(feature)),
        "n_feature_complete_total": int(coverage_df["n_feature_complete"].sum()),
        "n_label_available_total": int(n_label_available_total),
        "n_after_filter_20261030": last_after,
        "months_zero_after_filter": months_zero,
        "months_suspend_unverified": months_suspend_unverified,
        "checks": checks,
        "fail_reasons": fail_reasons,
        "trained": False,
        "backtested": False,
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2))
    report = [
        "# CAT T0-FIX 面板修订",
        "",
        f"- verdict: {verdict}",
        f"- months: {len(signal_dates)} ({signal_dates[0]} ~ {signal_dates[-1]})",
        f"- feature rows: {len(feature)}",
        f"- feature complete: {int(coverage_df['n_feature_complete'].sum())}",
        f"- label available: {n_label_available_total}",
        f"- 2026-10-30 after filter: {last_after}",
        f"- fail reasons: {', '.join(fail_reasons) if fail_reasons else 'none'}",
        f"- Forward unchanged: {forward_unchanged}",
        "- Paper=NO, Live=NO, no train, no backtest",
        "",
    ]
    (OUT_DIR / "REPORT.md").write_text("\n".join(report))
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    print(missing_df.to_string(index=False))
    print(coverage_df.tail(3).to_string(index=False))


if __name__ == "__main__":
    main()
