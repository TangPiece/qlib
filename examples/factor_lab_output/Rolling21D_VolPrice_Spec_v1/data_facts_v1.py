"""
Rolling21D_VolPrice_Spec_v1 数据事实只读统计。

职责：为 21 日滚动窗口量价模型规格草案提供数据事实（字段、日历、CSI300 PIT 覆盖率、
T+1 开盘可交易性、标签可算比例、21 日窗口完整度），写入同目录 DATA_FACTS.json。
约束：只读 ~/.qlib/qlib_data/cn_data；不训练、不计算 IC、不回测、不做任何填补；
不触碰 EP Forward。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/data_facts_v1.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
sys.path.insert(0, str(ALPHALENS_EXAMPLES))

import qlib_bridge as qb  # noqa: E402

PROVIDER = Path("~/.qlib/qlib_data/cn_data").expanduser()
MARKET = "csi300"
IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START = "2023-01-03"
H = 21  # 预注册主 horizon：T+1 开盘买入，T+21 收盘卖出
WIN = 21  # 特征窗口 T-20..T
LABEL_EXPR = "Ref($close, -21) / Ref($open, -1) - 1"
# 一字板判定：T+1 全天单一价格（high==low）且相对 T 收盘涨跌幅绝对值 >= 4.5%
# 选 4.5% 是为了同时覆盖 ST 5% / 主板 10% / 创业板科创板 20% 三种涨跌幅限制
ONE_WORD_MIN_ABS_RET = 0.045
# 开盘跳空诊断阈值（与 Qlib REG_CN.limit_threshold 一致，仅作参考，不区分板块）
GAP_LIMIT_THRESHOLD = 0.095

# 字段名中出现以下关键字视为换手率 / 股本类字段
TURNOVER_KEYWORDS = ("turnover_rate", "turn_rate", "share", "float", "mktcap", "market_cap", "circ", "mv")


def scan_fields() -> dict:
    """扫描 features 目录，统计每个非 L2 字段在多少只股票目录中存在。"""
    counts: dict = {}
    l2_fields = set()
    n_inst = 0
    for inst_dir in (PROVIDER / "features").iterdir():
        if not inst_dir.is_dir():
            continue
        n_inst += 1
        for f in inst_dir.iterdir():
            name = f.name
            if not name.endswith(".day.bin"):
                continue
            field = name[: -len(".day.bin")]
            if field.startswith("l2_"):
                l2_fields.add(field)
                continue
            counts[field] = counts.get(field, 0) + 1
    market_fields = ["open", "high", "low", "close", "volume", "amount", "vwap", "factor", "change", "adjclose"]
    fin_fields = sorted(k for k in counts if k not in market_fields)
    hits = sorted(k for k in list(counts) + sorted(l2_fields) if any(w in k for w in TURNOVER_KEYWORDS))
    return {
        "n_instrument_dirs": n_inst,
        "market_fields": {k: counts.get(k, 0) for k in market_fields},
        "financial_fields": {k: counts[k] for k in fin_fields},
        "n_l2_fields": len(l2_fields),
        "turnover_or_share_field_hits": hits,
        "turnover_rate_field_available": False if not hits else None,
        "float_or_total_share_field_available": False if not hits else None,
        "note_asset_turnover": "asset_turnover 为财务口径总资产周转率（营收/总资产），不是交易换手率",
    }


def calendar_facts(cal: pd.DatetimeIndex) -> dict:
    """日历首末日及 IS / OOS 交易日数。"""
    is_days = cal[(cal >= IS_START) & (cal <= IS_END)]
    oos_days = cal[cal >= OOS_START]
    # OOS 中标签已成熟（T+21 不晚于日历末日）的信号日
    matured = oos_days[: max(0, len(oos_days) - H)]
    return {
        "calendar_first": str(cal[0].date()),
        "calendar_last": str(cal[-1].date()),
        "is_window": [IS_START, IS_END],
        "is_trading_days": int(len(is_days)),
        "oos_window": [OOS_START, str(cal[-1].date())],
        "oos_trading_days": int(len(oos_days)),
        "oos_label_matured_last_signal_date": str(matured[-1].date()) if len(matured) else None,
        "oos_label_matured_signal_days": int(len(matured)),
    }


def load_panel(start: str, end: str) -> pd.DataFrame:
    """按 CSI300 时点成分拉取所需字段，返回 (date, asset) 索引的 DataFrame。"""
    from qlib.data import D

    fields = {
        "open": "$open",
        "high": "$high",
        "low": "$low",
        "close": "$close",
        "volume": "$volume",
        "amount": "$amount",
        "label": LABEL_EXPR,
        "n_open": "Ref($open, -1)",
        "n_high": "Ref($high, -1)",
        "n_low": "Ref($low, -1)",
        "n_close": "Ref($close, -1)",
        "n_volume": "Ref($volume, -1)",
        # 21 日窗口内有效观测数（Count 忽略 NaN），用于窗口完整度
        "cnt_amount_21": "Count($amount, %d)" % WIN,
        "cnt_volume_21": "Count($volume, %d)" % WIN,
        "cnt_close_21": "Count($close, %d)" % WIN,
    }
    raw = D.features(D.instruments(MARKET), list(fields.values()), start_time=start, end_time=end, freq="day")
    raw.columns = list(fields.keys())
    # Qlib 返回 (instrument, datetime)，统一成 (date, asset)
    raw = raw.swaplevel().sort_index()
    raw.index = raw.index.set_names(["date", "asset"])
    return raw


def coverage_block(pit_long: pd.MultiIndex, panel: pd.DataFrame) -> dict:
    """对 PIT 在册的 (date, asset) 统计字段覆盖率，并区分无行情行 / 有行但 NaN / volume==0。"""
    total = len(pit_long)
    has_row = pit_long.isin(panel.index)
    sub = panel.reindex(pit_long)
    out = {"pit_cells": int(total), "no_row_cells": int((~has_row).sum())}
    for col in ("open", "close", "volume", "amount"):
        v = sub[col].to_numpy(dtype=float)
        finite = np.isfinite(v)
        out[col] = {
            "valid_cells": int(finite.sum()),
            "coverage": float(finite.mean()) if total else None,
            "row_present_but_nan": int((has_row & ~finite).sum()),
            "no_row": int((~has_row).sum()),
        }
    vol = sub["volume"].to_numpy(dtype=float)
    out["volume_eq_0_cells"] = int((vol == 0).sum())
    return out


def tradability_block(sub: pd.DataFrame) -> dict:
    """T+1 开盘可交易性：停牌、一字涨停、一字跌停、开盘跳空 >= 9.5% 的比例（分母：T+1 在日历内的 PIT 行）。"""
    n_open = sub["n_open"].to_numpy(dtype=float)
    n_high = sub["n_high"].to_numpy(dtype=float)
    n_low = sub["n_low"].to_numpy(dtype=float)
    n_close = sub["n_close"].to_numpy(dtype=float)
    n_vol = sub["n_volume"].to_numpy(dtype=float)
    close = sub["close"].to_numpy(dtype=float)
    total = len(sub)
    # 停牌：T+1 开盘价非有限，或成交量非有限 / 为 0
    suspended = ~np.isfinite(n_open) | ~np.isfinite(n_vol) | (np.nan_to_num(n_vol, nan=0.0) <= 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        ret_next = n_close / close - 1.0
        gap = n_open / close - 1.0
    single_price = np.isfinite(n_high) & np.isfinite(n_low) & (n_high == n_low)
    one_word_up = ~suspended & single_price & (ret_next >= ONE_WORD_MIN_ABS_RET)
    one_word_down = ~suspended & single_price & (ret_next <= -ONE_WORD_MIN_ABS_RET)
    gap_up = ~suspended & np.isfinite(gap) & (gap >= GAP_LIMIT_THRESHOLD)
    return {
        "denominator_pit_rows": int(total),
        "t1_suspended": int(suspended.sum()),
        "t1_suspended_ratio": float(suspended.mean()) if total else None,
        "t1_one_word_limit_up": int(one_word_up.sum()),
        "t1_one_word_limit_up_ratio": float(one_word_up.mean()) if total else None,
        "t1_one_word_limit_down": int(one_word_down.sum()),
        "t1_one_word_limit_down_ratio": float(one_word_down.mean()) if total else None,
        "t1_open_gap_ge_9.5pct": int(gap_up.sum()),
        "t1_open_gap_ge_9.5pct_ratio": float(gap_up.mean()) if total else None,
        "definition": {
            "suspended": "T+1 $open 非有限，或 T+1 $volume 非有限或 <= 0",
            "one_word": "T+1 high==low 且 |close_T+1/close_T-1| >= 4.5%（覆盖 5%/10%/20% 涨跌幅制度）",
            "gap": "T+1 open/close_T-1 >= 9.5%，不区分板块，仅诊断",
        },
    }


def label_block(sub: pd.DataFrame) -> dict:
    """标签可算比例与每截面有效标签股票数。"""
    lab = sub["label"]
    finite = np.isfinite(lab.to_numpy(dtype=float))
    per_day = pd.Series(finite, index=sub.index).groupby(level="date").sum()
    return {
        "label_expr": LABEL_EXPR,
        "pit_rows": int(len(sub)),
        "label_valid": int(finite.sum()),
        "label_valid_ratio": float(finite.mean()) if len(sub) else None,
        "per_date_valid_mean": float(per_day.mean()),
        "per_date_valid_min": int(per_day.min()),
        "per_date_valid_max": int(per_day.max()),
        "label_stats": {
            "mean": float(np.nanmean(lab)),
            "median": float(np.nanmedian(lab)),
            "p01": float(np.nanpercentile(lab, 1)),
            "p99": float(np.nanpercentile(lab, 99)),
        },
    }


def window_block(sub: pd.DataFrame) -> dict:
    """21 日特征窗口完整度：窗口内有效观测数 == 21 / < 21 / < 15 的比例。"""
    out = {}
    for col in ("cnt_amount_21", "cnt_volume_21", "cnt_close_21"):
        c = sub[col].to_numpy(dtype=float)
        c = np.nan_to_num(c, nan=0.0)
        out[col] = {
            "full_21_ratio": float((c >= WIN).mean()),
            "lt_21_ratio": float((c < WIN).mean()),
            "lt_15_ratio": float((c < 15).mean()),
        }
    return out


def per_segment(pit: pd.DataFrame, panel: pd.DataFrame, start: str, end: str, matured_end: str | None) -> dict:
    """单个分段（IS / OOS）的全部统计。"""
    seg = pit.loc[(pit.index >= start) & (pit.index <= end)]
    long_idx = seg.stack()
    long_idx = long_idx[long_idx].index
    long_idx = long_idx.set_names(["date", "asset"])
    sub = panel.reindex(long_idx)
    # T+1 可交易性分母：T 日有收盘价，且 T 不是日历末日（末日没有 T+1）
    cal_last = pit.index.max()
    trad_sub = sub.dropna(subset=["close"])
    trad_sub = trad_sub.loc[trad_sub.index.get_level_values("date") < cal_last]
    res = {
        "window": [start, end],
        "coverage": coverage_block(long_idx, panel),
        "tradability_t1_open": tradability_block(trad_sub),
        "window_21d_completeness": window_block(sub),
    }
    if matured_end is not None:
        lab_sub = sub.loc[sub.index.get_level_values("date") <= pd.Timestamp(matured_end)]
        res["label"] = label_block(lab_sub)
        res["label"]["window"] = [start, matured_end]
    return res


def main() -> None:
    from qlib.data import D

    qb.init_qlib(str(PROVIDER))
    cal = pd.DatetimeIndex(D.calendar(freq="day"))
    cal_facts = calendar_facts(cal)
    end = cal_facts["calendar_last"]

    pit = qb.load_point_in_time_mask(MARKET, IS_START, end)
    panel = load_panel(IS_START, end)

    is_res = per_segment(pit, panel, IS_START, IS_END, IS_END)
    oos_res = per_segment(pit, panel, OOS_START, end, cal_facts["oos_label_matured_last_signal_date"])

    facts = {
        "package": "Rolling21D_VolPrice_Spec_v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "只读数据事实；未训练、未计算 IC、未回测、无填补",
        "paper": False,
        "live": False,
        "forward_untouched": None,  # 由执行侧在结束时用文件指纹校验后写入
        "provider": str(PROVIDER),
        "universe": "CSI300 PIT（csi300.txt 区间 + load_point_in_time_mask）",
        "fields": scan_fields(),
        "calendar": cal_facts,
        "pit_members_per_date": {
            "mean": float(pit.sum(axis=1).mean()),
            "min": int(pit.sum(axis=1).min()),
            "max": int(pit.sum(axis=1).max()),
        },
        "is": is_res,
        "oos": oos_res,
    }
    out = OUT_DIR / "DATA_FACTS.json"
    out.write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: facts[k] for k in ("calendar", "pit_members_per_date")}, ensure_ascii=False, indent=2))
    print("written:", out)


if __name__ == "__main__":
    main()
