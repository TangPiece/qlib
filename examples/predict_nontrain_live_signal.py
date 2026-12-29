#!/usr/bin/env python3
"""非训练策略的下一交易日预测。

公共层只做：识别 strategy_id、读本实验 tip/持仓、写本实验 live_signal/live_book。
真正选股进入各策略自己的函数，禁止借用其他策略名单，也禁止回退到训练模型脚本。
Paper=NO，Live=NO，不改 EP Forward，不写 mlruns。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
_BENCH = _EXAMPLES / "benchmarks" / "LightGBM"
_ALPHALENS = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_EXAMPLES), str(_BENCH), str(_ALPHALENS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from console_strategy_identity import infer_identity, resolve_identity  # noqa: E402
from export_positions_view import NAME_MAP_PATH, load_or_build_name_map  # noqa: E402

DEFAULT_OUT_DIR = _EXAMPLES / "console" / "data" / "runs"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()

# 各策略自己的预测函数在下方注册，未知 id 直接失败。
Predictor = Callable[..., Dict[str, Any]]


def _console_code(code: str) -> str:
    """持仓页代码：股票用 SH600000，ETF 保持 518880.SH。"""
    text = str(code).strip()
    if "." in text:
        return text.upper() if text.endswith((".SH", ".SZ")) else text
    return text.upper()


def _lower_code(code: str) -> str:
    """行情列名：股票小写，ETF 保持原样。"""
    text = str(code).strip()
    if "." in text:
        return text
    return text.lower()


def _item(code: str, score: Optional[float], name_map: Dict[str, str]) -> Dict[str, Any]:
    """live_signal 里的一只股票。"""
    shown = _console_code(code)
    return {
        "instrument": shown,
        "name": name_map.get(shown) or name_map.get(code) or "",
        "score": None if score is None or (isinstance(score, float) and not np.isfinite(score)) else float(score),
    }


def _read_json(path: Path) -> Optional[dict]:
    """读 JSON；不存在则 None。"""
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _json_max_date(path: Path) -> Optional[str]:
    """days[] 最大 date。"""
    payload = _read_json(path)
    if not payload:
        return None
    dates = [str(d.get("date") or "") for d in (payload.get("days") or []) if d.get("date")]
    return max(dates) if dates else None


def _book_tip(out_dir: Path, safe: str) -> str:
    """有 live_book 用账本末日，否则用回测持仓末日。"""
    tip = _json_max_date(out_dir / f"{safe}_live_book.json")
    if tip:
        return tip
    tip = _json_max_date(out_dir / f"{safe}_positions.json")
    if tip:
        return tip
    raise RuntimeError("无法确定持仓 tip：缺少 live_book 与 positions.json")


def _pick_day(days: List[dict], asof: str) -> Optional[dict]:
    """优先当天，否则最近一个不超过 asof 的交易日。"""
    best = None
    for day in days:
        date = str(day.get("date") or "")
        if date == asof:
            return day
        if date and date <= asof:
            best = day
    return best


def _holdings_asof(out_dir: Path, safe: str, asof: str) -> Tuple[str, List[str], str]:
    """当前持仓代码。live_book 优先。"""
    book = _read_json(out_dir / f"{safe}_live_book.json")
    source = "live_book"
    payload = book
    if not payload:
        payload = _read_json(out_dir / f"{safe}_positions.json")
        source = "positions_json"
    if not payload:
        raise RuntimeError(f"{safe} 缺少持仓文件")
    day = _pick_day(payload.get("days") or [], asof)
    if not day:
        raise RuntimeError(f"{safe} 在 {asof} 没有持仓快照")
    codes = [_console_code(x.get("instrument")) for x in (day.get("hold") or []) if x.get("instrument")]
    return str(day.get("date") or asof), codes, source


def _qlib_calendar() -> List[pd.Timestamp]:
    """本地 A 股交易日历，不含未下载的未来日。"""
    path = QLIB_DATA / "calendars" / "day.txt"
    days = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            days.append(pd.Timestamp(text).normalize())
    return days


def _next_day(calendar: Sequence[pd.Timestamp], tip: str) -> str:
    """tip 的下一交易日。日历里没有更晚的已下载日时，按工作日外推一天给信号用。"""
    tip_ts = pd.Timestamp(tip).normalize()
    for day in calendar:
        if day > tip_ts:
            return day.strftime("%Y-%m-%d")
    # 本地日历停在 tip 时，仍给出下一工作日，写入持仓再等行情覆盖。
    nxt = tip_ts + pd.Timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += pd.Timedelta(days=1)
    return nxt.strftime("%Y-%m-%d")


def _calendar_latest(calendar: Sequence[pd.Timestamp]) -> str:
    """本地日历末日。"""
    if not calendar:
        raise RuntimeError("本地交易日历为空")
    return calendar[-1].strftime("%Y-%m-%d")


def _features_to_wide(raw: pd.DataFrame, col_idx: int) -> pd.DataFrame:
    """Qlib 长表转 date × 小写代码宽表。"""
    import pit_turnover_audit_01 as base

    series = base.qb._to_date_asset_series(raw.iloc[:, col_idx])
    series.index = pd.MultiIndex.from_arrays(
        [
            series.index.get_level_values("date"),
            series.index.get_level_values("asset").str.lower(),
        ],
        names=["date", "asset"],
    )
    wide = base.qb._to_wide(series)
    wide.index = pd.to_datetime(wide.index).normalize()
    return wide


def _price_at(wide: pd.DataFrame, ts: pd.Timestamp, code: str) -> float:
    """取宽表一点。"""
    col = _lower_code(code)
    if ts not in wide.index or col not in wide.columns:
        return float("nan")
    try:
        return float(wide.at[ts, col])
    except (TypeError, ValueError):
        return float("nan")


def _csi300_members(end: str) -> Tuple[List[pd.Timestamp], Dict[np.datetime64, set], List[str]]:
    """CSI300 PIT 成分，结束日用本地日历而不是研究包 OOS_END。"""
    import pit_turnover_audit_01 as base

    calendar_np = base.load_calendar(base.QLIB_DATA / "calendars" / "day.txt")
    days_np = [d for d in calendar_np if d >= np.datetime64("2016-01-04", "D") and d <= np.datetime64(end, "D")]
    records, _bad = base.parse_csi300(base.QLIB_DATA / "instruments" / "csi300.txt")
    members = base.build_membership(records, days_np)
    symbols = sorted({c.lower() for day in members.values() for c in day})
    days = [pd.Timestamp(str(d)).normalize() for d in days_np]
    return days, members, symbols


def _init_qlib() -> None:
    """初始化本地 A 股库。"""
    import pit_turnover_audit_01 as base

    base.qb.init_qlib(str(base.QLIB_DATA))


def _topk_from_factor(
    factor: pd.DataFrame,
    members: Dict[np.datetime64, set],
    ts: pd.Timestamp,
    topk: int,
) -> List[Tuple[str, float]]:
    """信号日截面：成分内有效因子，高分做多，并列代码升序。"""
    day = np.datetime64(str(ts.date()))
    rows: List[Tuple[str, float]] = []
    for code in members.get(day, ()):
        value = _price_at(factor, ts, code)
        if np.isfinite(value):
            rows.append((_console_code(code), float(value)))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:topk]


def _equal_weight_actions(
    current: Sequence[str],
    target: Sequence[str],
) -> Tuple[List[str], List[str], List[str]]:
    """目标名单相对当前持仓的买卖与继续持有。"""
    cur = [_console_code(c) for c in current]
    tgt = [_console_code(c) for c in target]
    cur_set, tgt_set = set(cur), set(tgt)
    sells = [c for c in cur if c not in tgt_set]
    buys = [c for c in tgt if c not in cur_set]
    holds = [c for c in cur if c in tgt_set]
    return buys, sells, holds


def _hold_actions(current: Sequence[str]) -> Tuple[List[str], List[str], List[str]]:
    """非调仓日：买卖为空，继续拿自己的仓。"""
    holds = [_console_code(c) for c in current]
    return [], [], holds


def _is_step_rebalance(start: str, signal_date: str, execute_date: str, calendar: Sequence[pd.Timestamp], step: int) -> bool:
    """从 start 起每 step 个交易日为信号日，执行日是下一交易日。"""
    days = [d.strftime("%Y-%m-%d") for d in calendar if d >= pd.Timestamp(start)]
    if signal_date not in days:
        return False
    idx = days.index(signal_date)
    if idx % int(step) != 0:
        return False
    if idx + 1 >= len(days):
        # 下一交易日可能尚未写入本地日历，仍视为该信号日的执行日。
        return True
    return days[idx + 1] == execute_date


def _load_low_vol_factor(symbols: Sequence[str], end: str) -> pd.DataFrame:
    """LOW_VOL 自己的因子：-Std(adjclose 日收益, 21)。结束日用本地日历。"""
    import portfolio_low_vol_21d_oos_01 as port
    from qlib.data import D

    _init_qlib()
    raw = D.features(list(symbols), [port.EXPRESSION], start_time=port.LOAD_START, end_time=end, freq="day")
    if raw is None or raw.empty:
        raise RuntimeError("LOW_VOL 未取到因子")
    return _features_to_wide(raw, 0)


def _load_low_range_factor(symbols: Sequence[str], end: str) -> pd.DataFrame:
    """LOW_RANGE 自己的因子：-Mean((high-low)/close, 21)。"""
    import low_range_21d_csi300_oos_01 as rng
    from qlib.data import D

    _init_qlib()
    raw = D.features(list(symbols), [rng.EXPRESSION], start_time=rng.LOAD_START, end_time=end, freq="day")
    if raw is None or raw.empty:
        raise RuntimeError("LOW_RANGE 未取到因子")
    return _features_to_wide(raw, 0)


def _load_close_vwap_dev_factor(symbols: Sequence[str], end: str) -> pd.DataFrame:
    """LOW_CLOSE_VWAP_DEV 自己的因子：Abs(close/vwap-1) 的 21 日均值取负，min_periods=15。"""
    import low_close_vwap_dev_21d_csi300_oos_01 as cvd
    from qlib.data import D

    _init_qlib()
    raw = D.features(
        list(symbols),
        ["$close", "$vwap"],
        start_time=cvd.LOAD_START,
        end_time=end,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("LOW_CLOSE_VWAP_DEV 未取到行情")
    close_w = _features_to_wide(raw, 0)
    vwap_w = _features_to_wide(raw, 1)
    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.reindex_like(close_w).to_numpy(dtype=float)
    dev_bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    dev = np.abs(close_arr / vwap_arr - 1.0)
    dev = np.where(dev_bad, np.nan, dev)
    mean_dev = pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        21, min_periods=cvd.MIN_DEV_OBS
    ).mean()
    return -1.0 * mean_dev


def _load_upper_shadow_factor(symbols: Sequence[str], end: str) -> pd.DataFrame:
    """LOW_UPPER_SHADOW 自己的因子：上影比例 21 日均值取负，min_periods=15。"""
    import low_upper_shadow_21d_csi300_oos_01 as shadow
    from qlib.data import D

    _init_qlib()
    raw = D.features(
        list(symbols),
        ["$close", "$high"],
        start_time=shadow.LOAD_START,
        end_time=end,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("LOW_UPPER_SHADOW 未取到行情")
    close_w = _features_to_wide(raw, 0)
    high_w = _features_to_wide(raw, 1)
    close_arr = close_w.to_numpy(dtype=float)
    high_arr = high_w.reindex_like(close_w).to_numpy(dtype=float)
    shadow_bad = (~np.isfinite(close_arr)) | (close_arr <= 0) | (~np.isfinite(high_arr))
    shadow_v = (high_arr - close_arr) / close_arr
    shadow_v = np.where(shadow_bad, np.nan, shadow_v)
    mean_shadow = pd.DataFrame(shadow_v, index=close_w.index, columns=close_w.columns).rolling(
        21, min_periods=shadow.MIN_SHADOW_OBS
    ).mean()
    return -1.0 * mean_shadow


def _predict_low_factor(
    *,
    strategy_id: str,
    loader: Callable[[Sequence[str], str], pd.DataFrame],
    oos_start: str,
    step: int,
    topk: int,
    signal_date: str,
    execute_date: str,
    current: Sequence[str],
    calendar: Sequence[pd.Timestamp],
    data_end: str,
    **_unused: Any,
) -> Dict[str, Any]:
    """21 日调仓的单因子 Top10。非调仓日只拿自己的仓。"""
    extra: Dict[str, Any] = {"rebalance": False}
    if not _is_step_rebalance(oos_start, signal_date, execute_date, calendar, step):
        buys, sells, holds = _hold_actions(current)
        extra["score_map"] = {}
        return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}

    _days, members, symbols = _csi300_members(data_end)
    factor = loader(symbols, data_end)
    picked = _topk_from_factor(factor, members, pd.Timestamp(signal_date), topk)
    if len(picked) < topk:
        raise RuntimeError(f"{strategy_id} 在 {signal_date} 有效 Top{topk} 不足，实际 {len(picked)}")
    target = [code for code, _score in picked]
    buys, sells, holds = _equal_weight_actions(current, target)
    extra["rebalance"] = True
    extra["score_map"] = {code: score for code, score in picked}
    extra["target"] = target
    return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}


def predict_low_vol_21d(**kwargs: Any) -> Dict[str, Any]:
    """LOW_VOL 自己的预测。"""
    import portfolio_low_vol_21d_oos_01 as port
    import pit_turnover_audit_01 as base

    return _predict_low_factor(
        strategy_id="low_vol_21d",
        loader=_load_low_vol_factor,
        oos_start=base.OOS_START,
        step=port.STEP,
        topk=port.TOPK,
        **kwargs,
    )


def predict_low_range_21d(**kwargs: Any) -> Dict[str, Any]:
    """LOW_RANGE 自己的预测。"""
    import low_range_21d_csi300_oos_01 as rng

    return _predict_low_factor(
        strategy_id="low_range_21d",
        loader=_load_low_range_factor,
        oos_start=rng.OOS_START,
        step=rng.STEP,
        topk=rng.TOPK,
        **kwargs,
    )


def predict_low_close_vwap_dev_21d(**kwargs: Any) -> Dict[str, Any]:
    """LOW_CLOSE_VWAP_DEV 自己的预测。"""
    import low_close_vwap_dev_21d_csi300_oos_01 as cvd

    return _predict_low_factor(
        strategy_id="low_close_vwap_dev_21d",
        loader=_load_close_vwap_dev_factor,
        oos_start=cvd.OOS_START,
        step=cvd.STEP,
        topk=cvd.TOPK,
        **kwargs,
    )


def predict_low_upper_shadow_21d(**kwargs: Any) -> Dict[str, Any]:
    """LOW_UPPER_SHADOW 自己的预测。"""
    import low_upper_shadow_21d_csi300_oos_01 as shadow

    return _predict_low_factor(
        strategy_id="low_upper_shadow_21d",
        loader=_load_upper_shadow_factor,
        oos_start=shadow.OOS_START,
        step=shadow.STEP,
        topk=shadow.TOPK,
        **kwargs,
    )


def _load_regime_factors(symbols: Sequence[str], end: str):
    """REGIME 自己的 A/B 因子，不读 LOW_CLOSE_VWAP_DEV 的持仓文件。"""
    import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime
    from qlib.data import D

    _init_qlib()
    raw = D.features(
        list(symbols),
        ["$close", "$vwap"],
        start_time=regime.LOAD_START,
        end_time=end,
        freq="day",
    )
    if raw is None or raw.empty:
        raise RuntimeError("REGIME 未取到行情")
    close_w = _features_to_wide(raw, 0)
    vwap_w = _features_to_wide(raw, 1)
    close_arr = close_w.to_numpy(dtype=float)
    vwap_arr = vwap_w.reindex_like(close_w).to_numpy(dtype=float)
    dev_bad = (~np.isfinite(close_arr)) | (~np.isfinite(vwap_arr)) | (vwap_arr <= 0)
    dev = np.where(dev_bad, np.nan, np.abs(close_arr / vwap_arr - 1.0))
    f_a = -1.0 * pd.DataFrame(dev, index=close_w.index, columns=close_w.columns).rolling(
        21, min_periods=regime.MIN_OBS
    ).mean()
    vwap_df = pd.DataFrame(vwap_arr, index=close_w.index, columns=close_w.columns)
    vwap_lag = vwap_df.shift(21)
    mom_bad = (
        (~np.isfinite(vwap_arr))
        | (~np.isfinite(vwap_lag.to_numpy(dtype=float)))
        | (vwap_lag.to_numpy(dtype=float) <= 0)
    )
    mom = np.where(mom_bad, np.nan, vwap_arr / vwap_lag.to_numpy(dtype=float) - 1.0)
    f_b = pd.DataFrame(mom, index=close_w.index, columns=close_w.columns)
    bench = D.features(["sh000300"], ["$close"], start_time=regime.LOAD_START, end_time=end, freq="day")
    bench_s = __import__("pit_turnover_audit_01").qb._to_date_asset_series(bench.iloc[:, 0])
    bench_w = __import__("pit_turnover_audit_01").qb._to_wide(bench_s)
    bench_col = bench_w.iloc[:, 0]
    bench_col.index = pd.to_datetime(bench_col.index).normalize()
    return f_a, f_b, bench_col


def predict_regime_index_mom_volfilter_63d(
    *,
    signal_date: str,
    execute_date: str,
    current: Sequence[str],
    calendar: Sequence[pd.Timestamp],
    data_end: str,
    **_unused: Any,
) -> Dict[str, Any]:
    """REGIME 自己的 A/B 切换预测。即使落到 A 也当场重算 A。"""
    import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime

    extra: Dict[str, Any] = {"rebalance": False}
    days, members, symbols = _csi300_members(data_end)
    f_a, f_b, bench = _load_regime_factors(symbols, data_end)
    full_cal = [d for d in days]
    # 非调仓日也按上一信号日重算 A/B，信号文件写明本期 regime，不抄其他策略名单。
    grid = [d.strftime("%Y-%m-%d") for d in calendar if d >= pd.Timestamp(regime.OOS_START)]
    last_signal = signal_date
    if signal_date in grid:
        last_signal = grid[(grid.index(signal_date) // regime.STEP) * regime.STEP]
    mom, vol63, vol252, missing = regime._index_regime_fields(
        bench, full_cal, pd.Timestamp(last_signal)
    )
    use_b = (not missing) and (mom is not None and mom > regime.REGIME_MOM_THRESHOLD) and (
        vol63 is not None and vol252 is not None and vol63 < vol252
    )
    selected = "B" if use_b else "A"
    extra.update(
        {
            "selected_strategy": selected,
            "regime_signal_date": last_signal,
            "index_mom_63d": mom,
            "index_vol_63d": vol63,
            "index_vol_252d": vol252,
            "regime_window_missing": bool(missing),
        }
    )
    if not _is_step_rebalance(regime.OOS_START, signal_date, execute_date, calendar, regime.STEP):
        buys, sells, holds = _hold_actions(current)
        extra["score_map"] = {}
        return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}
    mom, vol63, vol252, missing = regime._index_regime_fields(
        bench, full_cal, pd.Timestamp(signal_date)
    )
    use_b = (not missing) and (mom is not None and mom > regime.REGIME_MOM_THRESHOLD) and (
        vol63 is not None and vol252 is not None and vol63 < vol252
    )
    selected = "B" if use_b else "A"
    factor = f_b if use_b else f_a
    picked = _topk_from_factor(factor, members, pd.Timestamp(signal_date), regime.TOPK)
    if len(picked) < regime.TOPK:
        raise RuntimeError(f"REGIME 在 {signal_date} 有效 Top{regime.TOPK} 不足，实际 {len(picked)}")
    target = [code for code, _score in picked]
    buys, sells, holds = _equal_weight_actions(current, target)
    extra.update(
        {
            "rebalance": True,
            "selected_strategy": selected,
            "index_mom_63d": mom,
            "index_vol_63d": vol63,
            "index_vol_252d": vol252,
            "regime_window_missing": bool(missing),
            "score_map": {code: score for code, score in picked},
            "target": target,
        }
    )
    return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}


def predict_regime_index_mom_volfilter_vwapmom_epdelta_63d(
    *,
    signal_date: str,
    execute_date: str,
    current: Sequence[str],
    calendar: Sequence[pd.Timestamp],
    data_end: str,
    **_unused: Any,
) -> Dict[str, Any]:
    """EPDELTA REGIME：切换规则同原包，A 用 EP Delta，B 用 VWAP_MOM。不抄其他策略名单。"""
    import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime
    import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_oos_01 as epdelta

    extra: Dict[str, Any] = {"rebalance": False, "a_strategy": "EP_Qlib_Delta", "b_strategy": "VWAP_MOM"}
    days, members, symbols = _csi300_members(data_end)
    _f_a_unused, f_b, bench = _load_regime_factors(symbols, data_end)
    full_cal = [d for d in days]
    grid = [d.strftime("%Y-%m-%d") for d in calendar if d >= pd.Timestamp(regime.OOS_START)]
    last_signal = signal_date
    if signal_date in grid:
        last_signal = grid[(grid.index(signal_date) // regime.STEP) * regime.STEP]
    mom, vol63, vol252, missing = regime._index_regime_fields(
        bench, full_cal, pd.Timestamp(last_signal)
    )
    use_b = (not missing) and (mom is not None and mom > regime.REGIME_MOM_THRESHOLD) and (
        vol63 is not None and vol252 is not None and vol63 < vol252
    )
    selected = "B" if use_b else "A"
    extra.update(
        {
            "selected_strategy": selected,
            "regime_signal_date": last_signal,
            "index_mom_63d": mom,
            "index_vol_63d": vol63,
            "index_vol_252d": vol252,
            "regime_window_missing": bool(missing),
        }
    )
    if not _is_step_rebalance(regime.OOS_START, signal_date, execute_date, calendar, regime.STEP):
        buys, sells, holds = _hold_actions(current)
        extra["score_map"] = {}
        return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}

    mom, vol63, vol252, missing = regime._index_regime_fields(
        bench, full_cal, pd.Timestamp(signal_date)
    )
    use_b = (not missing) and (mom is not None and mom > regime.REGIME_MOM_THRESHOLD) and (
        vol63 is not None and vol252 is not None and vol63 < vol252
    )
    selected = "B" if use_b else "A"
    if use_b:
        picked = _topk_from_factor(f_b, members, pd.Timestamp(signal_date), regime.TOPK)
    else:
        # A 日当场重算 EP，不读 EP_Qlib_Delta 的持仓文件。
        ep_w, pit, not_susp = epdelta._build_ep_panel(data_end)
        raw_top = epdelta._ep_top(ep_w, pit, not_susp, pd.Timestamp(signal_date))
        picked = [(_console_code(code), float(score)) for code, score in raw_top]
    if len(picked) < regime.TOPK:
        raise RuntimeError(
            f"EPDELTA REGIME 在 {signal_date} 有效 Top{regime.TOPK} 不足，实际 {len(picked)}"
        )
    target = [code for code, _score in picked]
    buys, sells, holds = _equal_weight_actions(current, target)
    extra.update(
        {
            "rebalance": True,
            "selected_strategy": selected,
            "index_mom_63d": mom,
            "index_vol_63d": vol63,
            "index_vol_252d": vol252,
            "regime_window_missing": bool(missing),
            "score_map": {code: score for code, score in picked},
            "target": target,
        }
    )
    return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}


def _cta_tip_key(signal_date: str) -> str:
    """CTA 研究包日期键 YYYYMMDD。"""
    return signal_date.replace("-", "")


def predict_cta_etf_trend_v1(
    *,
    signal_date: str,
    current: Sequence[str],
    **_unused: Any,
) -> Dict[str, Any]:
    """CTA v1：MA20/MA60，买卖都看趋势。"""
    import deepseek_cta_etf_trend_v1 as v1

    raw, hfq, _calendar = v1.load_panel()
    tip = _cta_tip_key(signal_date)
    held = {_console_code(c) for c in current}
    buys: List[str] = []
    sells: List[str] = []
    holds: List[str] = []
    score_map: Dict[str, float] = {}
    for code in v1.UNIVERSE:
        hist = hfq[hfq["ts_code"] == code].sort_values("trade_date")
        hist = hist[hist["trade_date"].astype(str) <= tip]
        close = hist["close"].astype(float)
        if len(close) < v1.SLOW:
            signal = 0
        else:
            ma_fast = float(close.iloc[-v1.FAST :].mean())
            ma_slow = float(close.iloc[-v1.SLOW :].mean())
            signal = 1 if ma_fast > ma_slow else 0
        score_map[code] = float(signal)
        if code in held and signal == 0:
            sells.append(code)
        elif code in held:
            holds.append(code)
        elif signal == 1:
            buys.append(code)
    return {
        "buys": buys,
        "sells": sells,
        "holds": holds,
        "extra": {"rebalance": True, "score_map": score_map, "rule": "ma20_ma60"},
    }


def predict_cta_etf_trend_v2_lowvol(
    *,
    signal_date: str,
    current: Sequence[str],
    **_unused: Any,
) -> Dict[str, Any]:
    """CTA v2：买入要 trend+lowvol，卖出只看 trend 死叉。"""
    import deepseek_cta_etf_trend_v1 as v1
    import deepseek_cta_etf_trend_v2_lowvol as v2

    _raw, hfq, _calendar = v1.load_panel()
    feats = v2.build_features(hfq)
    tip = _cta_tip_key(signal_date)
    held = {_console_code(c) for c in current}
    buys: List[str] = []
    sells: List[str] = []
    holds: List[str] = []
    score_map: Dict[str, float] = {}
    detail: Dict[str, Dict[str, int]] = {}
    for code in v2.UNIVERSE:
        row = v2._asof_row(feats[code], tip)
        trend = int(row["trend"]) if row is not None and pd.notna(row["trend"]) else 0
        lowvol = int(row["lowvol"]) if row is not None and pd.notna(row["lowvol"]) else 0
        entry = int(row["entry"]) if row is not None and pd.notna(row["entry"]) else 0
        score_map[code] = float(entry)
        detail[code] = {"trend": trend, "lowvol": lowvol, "entry": entry}
        if code in held and trend == 0:
            sells.append(code)
        elif code in held:
            holds.append(code)
        elif entry == 1:
            buys.append(code)
    return {
        "buys": buys,
        "sells": sells,
        "holds": holds,
        "extra": {"rebalance": True, "score_map": score_map, "detail": detail, "rule": "trend_and_lowvol"},
    }


def _ep_window_start(exp_name: str) -> str:
    """EP 的 IS / OOS 用各自窗口起点做 21 日网格。"""
    import momentum_trading_qc_v1 as mt

    if "_IS_" in exp_name:
        return mt.IS_START
    return mt.OOS_START


def _ep_scores_on(signal_date: str, data_end: str) -> pd.Series:
    """EP 自己的分数：PIT 财务 + 未复权收盘。不要求 T+21 退出日已经存在。"""
    import ep_qlib_backtest_lib_v1 as lib
    import fundamental_change_alpha as fca
    import momentum_trading_qc_v1 as mt
    import qlib_bridge as qb
    import value_earnings_yield_v1 as ey
    from qlib.contrib.data.fund_cn.compute import _build_asof_index
    from qlib.contrib.data.fund_cn.ingest import read_pit_frame

    qb.init_qlib()
    end = max(signal_date, data_end)
    fetch_start = qb.extend_start(mt.IS_START, mt.WARMUP_BARS)
    years = fca._years_span(mt.IS_START, end, lookback=2)
    pit_frame = read_pit_frame(years=years)
    pit_frame = pit_frame[pit_frame["metric_code"].isin([ey.NI_METRIC, ey.SHARES_METRIC])].copy()
    asof_index = _build_asof_index(pit_frame)
    close_adj = qb.load_close_wide("csi300", fetch_start, end, extra_bars=5)
    close_adj.index = pd.to_datetime(close_adj.index)
    factor = mt.load_factor_wide("csi300", fetch_start, end, extra_bars=5)
    factor.index = pd.to_datetime(factor.index)
    factor = factor.reindex(index=close_adj.index, columns=close_adj.columns)
    close_raw = mt.to_raw_price(close_adj, factor)
    ep_w, _, _ = ey.build_ep_panel(
        market="csi300",
        start=mt.IS_START,
        end=end,
        asof_index=asof_index,
        close_raw=close_raw,
    )
    ep_w.index = pd.to_datetime(ep_w.index)
    pit = qb.load_point_in_time_mask("csi300", mt.IS_START, end)
    pit.index = pd.to_datetime(pit.index)
    _, _, not_susp = qb.load_tradable_mask(
        "csi300",
        fetch_start,
        end,
        close_wide=close_adj.reindex(index=pit.index, columns=[c for c in pit.columns if c in close_adj.columns]),
        limit_threshold=qb.DEFAULT_LIMIT_THRESHOLD,
    )
    not_susp.index = pd.to_datetime(not_susp.index)
    sig = pd.Timestamp(signal_date).normalize()
    if sig not in ep_w.index or sig not in pit.index:
        raise RuntimeError(f"EP 在 {signal_date} 没有分数截面")
    names = mt.eligible_universe(
        ep_w.loc[sig],
        pit.loc[sig],
        not_susp.loc[sig] if sig in not_susp.index else pd.Series(dtype=bool),
    )
    row = ep_w.loc[sig].reindex(names).astype(float)
    row = row[np.isfinite(row.to_numpy(dtype=float))]
    row.index = [_console_code(c) for c in row.index]
    return row


def _ep_is_rebalance(exp_name: str, signal_date: str, execute_date: str, calendar: Sequence[pd.Timestamp]) -> bool:
    """EP 用对应窗口起点的 21 日网格。IS 在窗口结束后不再开新信号。"""
    import momentum_trading_qc_v1 as mt

    start = _ep_window_start(exp_name)
    days = [d for d in calendar if d >= pd.Timestamp(start)]
    if "_IS_" in exp_name:
        days = [d for d in days if d <= pd.Timestamp(mt.IS_END)]
        # IS 末日之后的持仓日不再调仓。
        if pd.Timestamp(signal_date) > pd.Timestamp(mt.IS_END):
            return False
    return _is_step_rebalance(start, signal_date, execute_date, days, mt.REBALANCE_BARS)


def predict_ep_qlib_delta(
    *,
    exp_name: str,
    signal_date: str,
    execute_date: str,
    current: Sequence[str],
    calendar: Sequence[pd.Timestamp],
    data_end: str,
    **_unused: Any,
) -> Dict[str, Any]:
    """EP Delta：信号日把 EP Top10 做成等权，差额换到目标名单。"""
    import ep_qlib_backtest_lib_v1 as lib

    extra: Dict[str, Any] = {"rebalance": False, "arm": "delta"}
    if not _ep_is_rebalance(exp_name, signal_date, execute_date, calendar):
        buys, sells, holds = _hold_actions(current)
        extra["score_map"] = {}
        return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}
    scores = _ep_scores_on(signal_date, data_end)
    picked = scores.sort_values(ascending=False).head(lib.TOP_K)
    target = [str(c) for c in picked.index]
    buys, sells, holds = _equal_weight_actions(current, target)
    extra.update({"rebalance": True, "score_map": {str(k): float(v) for k, v in picked.items()}, "target": target})
    return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}


def predict_ep_qlib_topk(
    *,
    exp_name: str,
    signal_date: str,
    execute_date: str,
    current: Sequence[str],
    calendar: Sequence[pd.Timestamp],
    data_end: str,
    **_unused: Any,
) -> Dict[str, Any]:
    """EP Topk：同一 EP 分数，但按 TopkDropout topk=10 / n_drop=2 换仓。"""
    import ep_qlib_backtest_lib_v1 as lib
    from qlib.contrib.strategy.signal_strategy import plan_topk_dropout

    extra: Dict[str, Any] = {"rebalance": False, "arm": "topk", "n_drop": lib.N_DROP}
    if not _ep_is_rebalance(exp_name, signal_date, execute_date, calendar):
        buys, sells, holds = _hold_actions(current)
        extra["score_map"] = {}
        return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}

    scores = _ep_scores_on(signal_date, data_end)
    held = [_console_code(c) for c in current]

    def get_first_n(items, n):
        return list(items)[: max(0, int(n))]

    def get_last_n(items, n):
        if n <= 0:
            return []
        return list(items)[-n:]

    def filter_stock(items):
        return list(items)

    def is_tradable(code, direction=None):
        del direction
        return True

    _today, sell, buy, _slot = plan_topk_dropout(
        scores,
        held,
        topk=lib.TOP_K,
        n_drop=lib.N_DROP,
        method_buy="top",
        method_sell="bottom",
        get_first_n=get_first_n,
        get_last_n=get_last_n,
        filter_stock=filter_stock,
        is_tradable=is_tradable,
    )
    sells = [_console_code(c) for c in list(sell)]
    buys = [_console_code(c) for c in list(buy)]
    sell_set = set(sells)
    holds = [c for c in held if c not in sell_set]
    extra.update(
        {
            "rebalance": True,
            "score_map": {str(k): float(v) for k, v in scores.items()},
            "target": holds + buys,
        }
    )
    return {"buys": buys, "sells": sells, "holds": holds, "extra": extra}


PREDICTORS: Dict[str, Predictor] = {
    "low_vol_21d": predict_low_vol_21d,
    "low_range_21d": predict_low_range_21d,
    "low_close_vwap_dev_21d": predict_low_close_vwap_dev_21d,
    "low_upper_shadow_21d": predict_low_upper_shadow_21d,
    "regime_index_mom_volfilter_63d": predict_regime_index_mom_volfilter_63d,
    "regime_index_mom_volfilter_vwapmom_epdelta_63d": predict_regime_index_mom_volfilter_vwapmom_epdelta_63d,
    "cta_etf_trend_v1": predict_cta_etf_trend_v1,
    "cta_etf_trend_v2_lowvol": predict_cta_etf_trend_v2_lowvol,
    "ep_qlib_delta": predict_ep_qlib_delta,
    "ep_qlib_topk": predict_ep_qlib_topk,
}


def _etf_latest() -> Optional[str]:
    """CTA 写入持仓看 ETF 日线末日，不用 A 股日历冒充。"""
    import deepseek_cta_etf_trend_v1 as v1

    raw = v1._read_daily("raw")
    if raw.empty:
        return None
    text = str(raw["trade_date"].astype(str).max())
    if len(text) == 8:
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def apply_book(exp_name: str, out_dir: Path) -> Path:
    """按本策略已有 live_signal 写入本策略 live_book。"""
    safe = exp_name.replace("/", "_")
    sig_path = out_dir / f"{safe}_live_signal.json"
    sig = _read_json(sig_path)
    if not sig:
        raise RuntimeError(f"缺少信号文件: {sig_path}，请先点「预测」")
    if sig.get("error"):
        raise RuntimeError(f"信号含错误，无法写入持仓: {sig.get('error')}")
    execute_date = str(sig.get("execute_date") or "")
    signal_date = str(sig.get("signal_date") or "")
    if not execute_date or not signal_date:
        raise RuntimeError("信号缺少 signal_date / execute_date")

    kind, strategy_id = resolve_identity(exp_name, _read_json(out_dir / f"{safe}_positions.json"))
    if strategy_id and str(strategy_id).startswith("cta_"):
        latest = _etf_latest()
    else:
        latest = _calendar_latest(_qlib_calendar())
    if not latest or latest < execute_date:
        raise RuntimeError(
            f"写入持仓须本地行情末日 >= 建议执行日（本地末日 {latest or '无'}，建议执行日 {execute_date}）"
        )

    book_path = out_dir / f"{safe}_live_book.json"
    tip = _json_max_date(book_path)
    if tip and tip >= execute_date:
        raise RuntimeError(f"live_book tip={tip} 已覆盖执行日 {execute_date}，无需重复写入")

    buys = [_console_code(x.get("instrument")) for x in (sig.get("buys") or []) if isinstance(x, dict)]
    sells = [_console_code(x.get("instrument")) for x in (sig.get("sells") or []) if isinstance(x, dict)]
    holds = [_console_code(x.get("instrument")) for x in (sig.get("holds") or []) if isinstance(x, dict)]
    sell_set = set(sells)
    holds = [c for c in holds if c not in sell_set]
    rolled = holds + [c for c in buys if c not in holds]
    name_map = load_or_build_name_map(Path(NAME_MAP_PATH))
    if strategy_id and str(strategy_id).startswith("cta_"):
        import export_cta_etf_trend_console_positions as cta_exp

        name_map = {**name_map, **cta_exp.ETF_NAMES}

    day = {
        "date": execute_date,
        "source": "predict_roll",
        "from_signal_date": signal_date,
        "hold": [
            {"instrument": code, "name": name_map.get(code) or "", "count_day": 1, "buy_date": execute_date if code in buys else None}
            for code in rolled
        ],
    }
    payload = _read_json(book_path) or {"exp_name": exp_name, "days": []}
    days = [d for d in (payload.get("days") or []) if str(d.get("date")) != execute_date]
    days.append(day)
    days.sort(key=lambda d: str(d.get("date") or ""))
    payload["exp_name"] = exp_name
    payload["days"] = days
    payload["strategy_kind"] = kind
    payload["strategy_id"] = strategy_id
    book_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    sig["book_rolled"] = True
    sig["book_tip"] = execute_date
    sig_path.write_text(json.dumps(sig, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"apply_book ok exp={exp_name} execute_date={execute_date} n_hold={len(rolled)}")
    return sig_path


def run(exp_name: str, out_dir: Path, no_roll: bool = True, reset_book: bool = False) -> Path:
    """按该实验自己的 strategy_id 预测 tip 的下一交易日。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = exp_name.replace("/", "_")
    pos_path = out_dir / f"{safe}_positions.json"
    payload = _read_json(pos_path) or {}
    kind, strategy_id = resolve_identity(exp_name, payload)
    # 三腿诊断非正式 HIST，且 399101 PIT 仍 FAIL，禁止生成下一交易日信号。
    if strategy_id in {"triple_sleeve_diagnostic", "triple_sleeve_2006_diagnostic"}:
        raise RuntimeError(
            f"{exp_name} 是 DIAGNOSTIC_ONLY 三腿诊断组合："
            "399101 PIT 仍 FAIL，正式 HIST 仍为 FAIL，不提供下一交易日预测。"
            "拒绝回退到训练模型或其他策略。"
        )
    if not strategy_id or strategy_id not in PREDICTORS:
        inferred_kind, inferred_id = infer_identity(exp_name)
        raise RuntimeError(
            f"{exp_name} 未登记可预测的 strategy_id"
            f"（kind={kind or inferred_kind}, id={strategy_id or inferred_id}）。"
            "拒绝回退到训练模型或其他策略。"
        )

    if reset_book:
        book_path = out_dir / f"{safe}_live_book.json"
        if book_path.exists():
            book_path.unlink()

    calendar = _qlib_calendar()
    data_end = _calendar_latest(calendar)
    book_tip = _book_tip(out_dir, safe)
    if data_end < book_tip and not str(strategy_id).startswith("cta_"):
        raise RuntimeError(f"本地行情尚无持仓 tip {book_tip}，请先更新行情后再预测下一交易日")
    signal_date = book_tip
    execute_date = _next_day(calendar, signal_date)
    hold_date, current, holdings_source = _holdings_asof(out_dir, safe, signal_date)

    predictor = PREDICTORS[strategy_id]
    result = predictor(
        exp_name=exp_name,
        signal_date=signal_date,
        execute_date=execute_date,
        current=current,
        calendar=calendar,
        data_end=data_end,
    )
    extra = result.get("extra") or {}
    score_map = extra.get("score_map") or {}
    name_map = load_or_build_name_map(Path(NAME_MAP_PATH))
    if str(strategy_id).startswith("cta_"):
        import export_cta_etf_trend_console_positions as cta_exp

        name_map = {**name_map, **cta_exp.ETF_NAMES}

    buys = result["buys"]
    sells = result["sells"]
    holds = result["holds"]
    note = (
        f"非训练策略 {strategy_id} 按自己的冻结规则预测。"
        f"信号日=持仓 tip {signal_date}，执行日={execute_date}。"
        f"持仓来源={holdings_source}（asof={hold_date}）。"
    )
    if extra.get("selected_strategy"):
        note += f" 本期 regime={extra['selected_strategy']}。"
    if extra.get("rebalance") is False:
        note += " 执行日不是该策略调仓日，继续持有本策略当前仓。"
    if no_roll:
        note += " （未写入 live_book。）"

    out = {
        "exp_name": exp_name,
        "recorder_id": payload.get("recorder_id"),
        "strategy_kind": kind,
        "strategy_id": strategy_id,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "book_tip": book_tip,
        "signal_date": signal_date,
        "execute_date": execute_date,
        "holdings_asof": hold_date,
        "holdings_source": holdings_source,
        "pred_updated": False,
        "book_rolled": False,
        "error": None,
        "n_buy": len(buys),
        "n_sell": len(sells),
        "n_hold": len(holds),
        "buys": [_item(c, score_map.get(c), name_map) for c in buys],
        "sells": [_item(c, score_map.get(c), name_map) for c in sells],
        "holds": [_item(c, score_map.get(c), name_map) for c in holds],
        "regime": extra.get("selected_strategy"),
        "regime_signal_date": extra.get("regime_signal_date"),
        "rebalance": extra.get("rebalance"),
        "arm": extra.get("arm"),
        "note": note,
        "paper": False,
        "live": False,
    }
    out_path = out_dir / f"{safe}_live_signal.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"wrote {out_path} strategy_id={strategy_id} "
        f"signal={signal_date} execute={execute_date} "
        f"buy={len(buys)} sell={len(sells)} hold={len(holds)}"
    )
    if not no_roll:
        apply_book(exp_name, out_dir)
    return out_path


def main(argv: Optional[List[str]] = None) -> None:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="Non-train strategy next-day signal")
    parser.add_argument("--exp_name", required=True)
    parser.add_argument("--out_dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--no_roll", action="store_true")
    parser.add_argument("--reset_book", action="store_true")
    parser.add_argument("--apply_book", action="store_true")
    args = parser.parse_args(argv)
    if args.apply_book:
        apply_book(args.exp_name, args.out_dir)
        return
    run(args.exp_name, args.out_dir, no_roll=True if args.no_roll or True else False, reset_book=args.reset_book)


if __name__ == "__main__":
    main()
