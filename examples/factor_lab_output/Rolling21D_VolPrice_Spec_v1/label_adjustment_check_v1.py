"""
Rolling21D_VolPrice_Spec_v1_Revision —— 标签复权口径只读核验。

目的：确认标签 Ref($close,-21)/Ref($open,-1)-1 中 T+1 开盘价与 T+21 收盘价是否使用同一复权基准，
并给出 open / close / high / low / vwap / volume / amount / factor / change / adjclose 的经验口径。
只读 ~/.qlib/qlib_data/cn_data；不训练、不计算 IC、不回测、不填补。结果写入 LABEL_ADJUSTMENT_CHECK.json。

判定思路（数据内部一致性，不依赖外部公司行为清单）：
- 复权因子实质变化日（|factor_T/factor_{T-1}-1| > 0.5%）视为除权除息日。若 $open 与 $close 用同一复权因子，
  则除权日的「复权隔夜跳空」open_T/close_{T-1}-1 应与普通日同分布；而用原始价（价/factor）计算的跳空
  在除权日应明显为负（分红 / 送转）。
- 若 $open 与 $close/$high/$low 用不同因子，日内 OHLC 关系会被破坏（high < max(open, close) 等）。
- $volume 若与价格同因子调整（volume_adj = volume_raw / factor），则 amount/(vwap*volume) 在除权日不跳变。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/label_adjustment_check_v1.py
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
PROVIDER = "~/.qlib/qlib_data/cn_data"
MARKET = "csi300"
START, IS_START = "2016-11-01", "2017-01-03"
LABEL_EXPR = "Ref($close, -21) / Ref($open, -1) - 1"
FIELDS = ["$open", "$high", "$low", "$close", "$volume", "$amount", "$vwap", "$factor", "$change", "$adjclose"]
MATERIAL_FACTOR_CHANGE = 0.005  # 实质除权除息阈值
NOISE_FACTOR_CHANGE = 0.0005  # 取整噪声上限，低于此视为无公司行为
# 早一版本的数据快照（每日更新脚本保留的整包备份），用于核对复权基准是否随新数据回改历史
BACKUP_DIR = Path("~/.qlib/qlib_data/cn_data.bak_20261218_213707").expanduser()
CURRENT_DIR = Path(PROVIDER).expanduser()


def read_bin(path: Path) -> tuple[int, np.ndarray]:
    """读取 Qlib .day.bin：首个 float32 为起始日历下标，其后为逐日数值。"""
    arr = np.fromfile(path, dtype="<f4")
    return int(arr[0]), arr[1:]


def base_stability(members: list[str], cal_new: pd.DatetimeIndex) -> dict:
    """比较当前数据与备份快照在重叠历史上的 close / factor 是否一致。

    若备份之后新增的交易日里有实质除权，而该股历史复权价未被改写，说明复权基准固定（历史 PIT 稳定）；
    若历史被整体缩放，说明是以最新日为基准的前复权（历史值依赖未来公司行为）。
    """
    if not BACKUP_DIR.exists():
        return {"status": "NOT_AVAILABLE"}
    bak_cal = pd.DatetimeIndex(pd.read_csv(BACKUP_DIR / "calendars/day.txt", header=None)[0])
    n_cmp = n_close_diff = n_factor_diff = 0
    new_exdiv = []
    exdiv_history_rescaled = 0
    for inst in members:
        code = inst.lower()
        p_new, p_bak = CURRENT_DIR / "features" / code, BACKUP_DIR / "features" / code
        if not ((p_new / "close.day.bin").exists() and (p_bak / "close.day.bin").exists()):
            continue
        s_new, c_new = read_bin(p_new / "close.day.bin")
        s_bak, c_bak = read_bin(p_bak / "close.day.bin")
        _, f_new = read_bin(p_new / "factor.day.bin")
        _, f_bak = read_bin(p_bak / "factor.day.bin")
        if s_new != s_bak:
            continue
        m = min(len(c_bak), len(c_new))
        if m < 2:
            continue
        n_cmp += 1
        both = np.isfinite(c_new[:m]) & np.isfinite(c_bak[:m])
        close_diff = bool(np.any(np.abs(c_new[:m][both] - c_bak[:m][both]) > 1e-6 * np.abs(c_bak[:m][both])))
        fb = np.isfinite(f_new[:m]) & np.isfinite(f_bak[:m])
        factor_diff = bool(np.any(np.abs(f_new[:m][fb] - f_bak[:m][fb]) > 1e-6 * np.abs(f_bak[:m][fb])))
        n_close_diff += close_diff
        n_factor_diff += factor_diff
        # 备份末日之后新增日中是否出现实质除权
        if len(f_new) > m and np.isfinite(f_new[m - 1]):
            tail = f_new[m - 1 :]
            ratios = np.abs(tail[1:] / tail[:-1] - 1)
            if np.nanmax(ratios) > MATERIAL_FACTOR_CHANGE:
                new_exdiv.append(inst)
                exdiv_history_rescaled += close_diff
    return {
        "status": "OK",
        "backup_dir_name": BACKUP_DIR.name,
        "backup_calendar_last": str(bak_cal[-1].date()),
        "current_calendar_last": str(cal_new[-1].date()),
        "instruments_compared": n_cmp,
        "instruments_history_close_changed": n_close_diff,
        "instruments_history_factor_changed": n_factor_diff,
        "instruments_with_material_exdiv_after_backup": new_exdiv,
        "of_which_history_rescaled": exdiv_history_rescaled,
        "note": "两版快照只相差少数交易日；若期间无实质除权，本项无法区分前复权与固定基准",
    }


def q(s: pd.Series, ps=(1, 50, 99)) -> dict:
    """返回给定分位数与均值、样本数，忽略 NaN / Inf。"""
    v = s.replace([np.inf, -np.inf], np.nan).dropna().to_numpy(dtype=float)
    if v.size == 0:
        return {"n": 0}
    out = {"n": int(v.size), "mean": float(v.mean())}
    for p in ps:
        out["p%02d" % p] = float(np.percentile(v, p))
    return out


def main() -> None:
    import qlib
    from qlib.config import REG_CN
    from qlib.data import D

    qlib.init(provider_uri=PROVIDER, region=REG_CN)
    cal = pd.DatetimeIndex(D.calendar(freq="day"))
    end = str(cal[-1].date())

    # CSI300 历史上全部成分（不限 span，取全段行情，用于口径核验，不是研究样本）
    members = sorted(D.list_instruments(D.instruments(MARKET), start_time=IS_START, end_time=end, as_list=True))
    df = D.features(members, FIELDS + [LABEL_EXPR], start_time=START, end_time=end, freq="day")
    df.columns = [c.lstrip("$") for c in FIELDS] + ["label_expr"]
    df = df.sort_index()
    g = df.groupby(level="instrument", group_keys=False)

    prev_close = g["close"].shift(1)
    prev_factor = g["factor"].shift(1)
    valid_prev = prev_close.notna() & prev_factor.notna() & df["close"].notna() & df["factor"].notna()
    # factor 由「取整到分的原始价」反推，float32 存储，日间有约 0.1% 量级的噪声；
    # 实质除权除息日取 |factor 比 - 1| > 0.5%（覆盖常见分红与送转），噪声日取 < 0.05%
    fratio_abs = (df["factor"] / prev_factor - 1).abs()
    fchg = valid_prev & (fratio_abs > MATERIAL_FACTOR_CHANGE)
    normal = valid_prev & (fratio_abs < NOISE_FACTOR_CHANGE)

    raw_close = df["close"] / df["factor"]
    raw_open = df["open"] / df["factor"]
    raw_prev_close = prev_close / prev_factor

    adj_gap = df["open"] / prev_close - 1
    raw_gap = raw_open / raw_prev_close - 1
    adj_chg = df["close"] / prev_close - 1
    raw_chg = raw_close / raw_prev_close - 1

    # C1：factor 首末值与单调性（判断前复权 / 后复权）
    last_factor = g["factor"].last()
    first_factor = g["factor"].first()
    fac_ratio = df["factor"] / prev_factor
    c1 = {
        "n_instruments": int(len(members)),
        "last_factor": q(last_factor),
        "first_factor_in_window": q(first_factor),
        "share_last_factor_eq_1": float((last_factor.sub(1).abs() < 1e-6).mean()),
        "material_factor_change_days": int(fchg.sum()),
        "noise_level_days": int(normal.sum()),
        "between_noise_and_material_days": int((valid_prev & ~fchg & ~normal).sum()),
        "factor_ratio_on_change_days": q(fac_ratio[fchg]),
        "share_change_days_factor_up": float((fac_ratio[fchg] > 1).mean()) if fchg.any() else None,
    }

    # C2：adjclose 与 close 的关系
    r_adj = df["adjclose"] / df["close"]
    c2 = {
        "adjclose_over_close": q(r_adj),
        "share_adjclose_eq_close": float(((r_adj - 1).abs() < 1e-6).mean()),
        "adjclose_over_close_std_within_instrument": q(r_adj.groupby(level="instrument").std()),
    }

    # C3：$change 是复权收益还是原始收益（看除权日）
    c3 = {
        "abs_change_minus_adj_chg_normal": q((df["change"] - adj_chg)[normal].abs(), (50, 99)),
        "abs_change_minus_adj_chg_factor_days": q((df["change"] - adj_chg)[fchg].abs(), (50, 99)),
        "abs_change_minus_raw_chg_factor_days": q((df["change"] - raw_chg)[fchg].abs(), (50, 99)),
    }

    # C4：开盘价与收盘价是否同一复权基准（除权日隔夜跳空）
    c4 = {
        "abs_adj_overnight_gap_normal_days": q(adj_gap[normal].abs(), (50, 99)),
        "abs_adj_overnight_gap_factor_days": q(adj_gap[fchg].abs(), (50, 99)),
        "adj_overnight_gap_normal_days": q(adj_gap[normal]),
        "adj_overnight_gap_factor_days": q(adj_gap[fchg]),
        "raw_overnight_gap_factor_days": q(raw_gap[fchg]),
        "raw_overnight_gap_normal_days": q(raw_gap[normal]),
    }

    # C5：日内 OHLC 关系（不同因子会破坏）
    ok = df[["open", "high", "low", "close"]].notna().all(axis=1)
    tol = 1e-4 * df["close"]
    viol_high = (df["high"] < np.maximum(df["open"], df["close"]) - tol) & ok
    viol_low = (df["low"] > np.minimum(df["open"], df["close"]) + tol) & ok
    vw_ok = ok & df["vwap"].notna()
    vwap_out = vw_ok & ((df["vwap"] > df["high"] * 1.001) | (df["vwap"] < df["low"] * 0.999))
    c5 = {
        "ohlc_rows": int(ok.sum()),
        "high_below_max_open_close": int(viol_high.sum()),
        "low_above_min_open_close": int(viol_low.sum()),
        "vwap_rows": int(vw_ok.sum()),
        "vwap_outside_low_high_0p1pct": int(vwap_out.sum()),
        "vwap_over_close": q(df["vwap"] / df["close"]),
    }

    # C6：volume 是否与价格同因子调整；amount 是否为原始金额
    unit = df["amount"] / (df["vwap"] * df["volume"])
    unit_raw = df["amount"] / ((df["vwap"] / df["factor"]) * df["volume"])
    prev_unit = unit.groupby(level="instrument").shift(1)
    c6 = {
        "amount_over_adjvwap_x_volume": q(unit),
        "amount_over_rawvwap_x_volume": q(unit_raw),
        "unit_jump_on_factor_days_abs_logratio": q(np.log(unit / prev_unit)[fchg].abs(), (50, 99)),
        "unit_jump_on_normal_days_abs_logratio": q(np.log(unit / prev_unit)[normal].abs(), (50, 99)),
    }

    # C7：标签可复现——Qlib 表达式 vs 按日历位移手算
    close_n21 = g["close"].shift(-21)
    open_n1 = g["open"].shift(-1)
    manual = close_n21 / open_n1 - 1
    sel = df.index.get_level_values("datetime") >= pd.Timestamp(IS_START)
    both = sel & manual.notna() & df["label_expr"].notna()
    diff = (manual - df["label_expr"])[both].abs()
    # 标签窗口内（T+1..T+21）是否发生复权因子变化：此时复权标签 = 原始价收益 × 因子比（含分红再投资）
    fchg_int = fchg.astype(float)
    # 区间 [T+2, T+21] 内的因子变化次数（T+1 开盘到 T+21 收盘之间的除权日）
    roll_next = fchg_int.groupby(level="instrument", group_keys=False).apply(
        lambda s: s[::-1].rolling(20, min_periods=1).sum()[::-1].shift(-2)
    )
    raw_label = (close_n21 / g["factor"].shift(-21)) / (open_n1 / g["factor"].shift(-1)) - 1
    # 用标签两端因子比直接判断区间内是否有公司行为（可覆盖停牌期间除权、复牌日才体现的情况）
    f_span = (g["factor"].shift(-21) / g["factor"].shift(-1) - 1).abs()
    no_ca = both & (f_span < NOISE_FACTOR_CHANGE)
    has_ca = both & (f_span > MATERIAL_FACTOR_CHANGE)
    c7 = {
        "label_rows_compared": int(both.sum()),
        "max_abs_diff_expr_vs_manual": float(diff.max()) if len(diff) else None,
        "share_label_window_with_material_factor_change": float(has_ca.sum() / both.sum()),
        "share_label_window_material_exdiv_by_daily_scan": float((roll_next[both] > 0).mean()),
        "max_abs_diff_adj_vs_raw_label_when_no_factor_change": float(
            (df["label_expr"] - raw_label)[no_ca].abs().max()
        ),
        "adj_minus_raw_label_when_factor_change": q((df["label_expr"] - raw_label)[has_ca]),
        "meaning": "复权标签 = 原始价收益 × 区间因子比；区间内有分红送转时复权标签高于原始价收益（分红再投资、送转中性化）",
    }

    # C8：复权基准是否随新数据回改历史（与备份快照对比）
    c8 = base_stability(members, cal)

    # 判定：同一复权基准（内部一致性）
    gap_normal_med = float(adj_gap[normal].abs().median())
    gap_fchg_med = float(adj_gap[fchg].abs().median())
    raw_fchg_med = float(raw_gap[fchg].median())
    label_diff = c7["max_abs_diff_expr_vs_manual"]
    label_ok = label_diff is not None and label_diff < 1e-6
    same_base = (
        c5["high_below_max_open_close"] == 0
        and c5["low_above_min_open_close"] == 0
        and gap_fchg_med < 0.01
        and raw_fchg_med < -0.005
        and label_ok
    )
    verdict = {
        "open_close_same_adjustment_base": "PASS" if same_base else "CONDITIONAL",
        "label_reproducible": "PASS" if label_ok else "FAIL",
        "external_corporate_action_verification": "UNVERIFIED",
        "external_note": "未接入交易所公司行为公告，无法独立核对 factor 的数值是否与真实分红送转一致",
        "criteria": {
            "ohlc_violations": "high<max(open,close) 与 low>min(open,close) 均为 0",
            "adj_gap_factor_days_median_abs": "< 1%",
            "raw_gap_factor_days_median": "< -0.5%（原始价在除权日应出现负跳空）",
            "label_expr_vs_manual": "< 1e-6",
        },
        "gap_normal_median_abs": gap_normal_med,
        "gap_factor_days_median_abs": gap_fchg_med,
        "raw_gap_factor_days_median": raw_fchg_med,
    }

    out = {
        "package": "Rolling21D_VolPrice_Spec_v1_Revision",
        "check": "label_adjustment",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "只读口径核验；CSI300 历史全部成分全段行情；不训练/不评价/不回测/不填补",
        "window": [START, end],
        "C1_factor": c1,
        "C2_adjclose": c2,
        "C3_change_field": c3,
        "C4_overnight_gap": c4,
        "C5_intraday_consistency": c5,
        "C6_volume_amount_units": c6,
        "C7_label_reproducibility": c7,
        "C8_base_stability_vs_backup": c8,
        "thresholds": {"material_factor_change": MATERIAL_FACTOR_CHANGE, "noise_factor_change": NOISE_FACTOR_CHANGE},
        "verdict": verdict,
    }
    path = OUT_DIR / "LABEL_ADJUSTMENT_CHECK.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    print("written:", path)


if __name__ == "__main__":
    main()
