#!/usr/bin/env python3
"""DEEPSEEK_FIXED10_ETF_CASH_2017_2026_01。

按 DeepSeek 冻结规格执行，不改 10 个标的、不改规则、不搜参：
- 固定 10 只 ETF，允许空仓。
- 先做 C0 数据核对；通过后做月度动量+均线回测。
- 信号用后复权收盘价；成交用未复权开盘价。
- Paper=NO；Live=NO；不改 EP Forward。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import qlib
from qlib.data import D

PACKAGE = "DEEPSEEK_FIXED10_ETF_CASH_2017_2026_01"
OUT = Path(__file__).resolve().parent / "factor_lab_output" / PACKAGE
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
ETF_BASE = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据")

# DeepSeek 固定的 10 个代码，顺序不参与排序；并列时按代码升序。
CODES: Tuple[str, ...] = (
    "510300.SH",
    "510500.SH",
    "159915.SZ",
    "512100.SH",
    "510880.SH",
    "159928.SZ",
    "159929.SZ",
    "512880.SH",
    "518880.SH",
    "511010.SH",
)
NAMES = {
    "510300.SH": "华泰柏瑞沪深300ETF",
    "510500.SH": "南方中证500ETF",
    "159915.SZ": "易方达创业板ETF",
    "512100.SH": "南方中证1000ETF",
    "510880.SH": "华泰柏瑞上证红利ETF",
    "159928.SZ": "汇添富中证主要消费ETF",
    "159929.SZ": "汇添富中证医药卫生ETF",
    "512880.SH": "国泰中证全指证券公司ETF",
    "518880.SH": "华安易富黄金ETF",
    "511010.SH": "国泰上证5年期国债ETF",
}

LOAD_START = "2016-01-04"  # C0 要求 2016 年起，供 2017 年 120 日回看
RESEARCH_START = "2017-01-03"
RESEARCH_END = "2026-12-11"
INITIAL_CASH = 1_000_000.0
LOT = 100
TOPN = 3
TARGET_W = 1.0 / 3.0
MOM_WIN = 120
MA_WIN = 60
COMM_RATE = 0.00025  # 单边 0.025%
MIN_COMM = 5.0
SLIPPAGE = 0.0005  # 单边 0.05%
# 分红引起的 adj_factor 跳变通常小于 6%；份额拆分/合并会到几十个百分点。
SPLIT_ADJ_THRESHOLD = 0.20
TRADABLE_RATIO_MIN = 0.95


def _sha256(path: Path) -> str:
    """分块计算文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """只读记录 EP Forward 目录指纹，执行前后对比用。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON；NaN 写成 null。"""

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(pd.Timestamp(o).date())
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=_default), encoding="utf-8")


def _ymd(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).strftime("%Y-%m-%d")


def _yyyymmdd(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).strftime("%Y%m%d")


def load_calendar() -> List[pd.Timestamp]:
    """读取 Qlib 交易日历。"""
    path = QLIB_DATA / "calendars" / "day.txt"
    days = [pd.Timestamp(x.strip()) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return days


def load_etf_panel() -> pd.DataFrame:
    """读取 10 只 ETF 的未复权价与后复权因子。

    未复权文件没有 adj_factor。后复权 close/open 与 未复权价 * adj_factor 对齐，
    因此信号价 close_adj 直接取后复权 close。
    """
    raw_cols = ["ts_code", "trade_date", "open", "close", "vol", "amount"]
    hfq_cols = ["ts_code", "trade_date", "open", "close", "adj_factor"]
    raw = pd.concat(
        [
            pd.read_parquet(ETF_BASE / "日线数据" / "ETF日线_2010-2025_快上车整理.parquet", columns=raw_cols),
            pd.read_parquet(ETF_BASE / "日线数据" / "ETF日线_2026_快上车整理.parquet", columns=raw_cols),
        ],
        ignore_index=True,
    )
    hfq = pd.concat(
        [
            pd.read_parquet(ETF_BASE / "ETF后复权" / "日线" / "ETF日线_2010-2025_快上车整理.parquet", columns=hfq_cols),
            pd.read_parquet(ETF_BASE / "ETF后复权" / "日线" / "ETF日线_2026_快上车整理.parquet", columns=hfq_cols),
        ],
        ignore_index=True,
    )
    raw = raw[raw["ts_code"].isin(CODES)].copy()
    hfq = hfq[hfq["ts_code"].isin(CODES)].copy()
    raw["date"] = pd.to_datetime(raw["trade_date"])
    hfq["date"] = pd.to_datetime(hfq["trade_date"])
    hfq = hfq.rename(columns={"open": "open_hfq", "close": "close_hfq"})
    panel = raw.merge(
        hfq[["ts_code", "date", "open_hfq", "close_hfq", "adj_factor"]],
        on=["ts_code", "date"],
        how="outer",
    )
    panel = panel.rename(columns={"ts_code": "code", "open": "open_raw", "close": "close_raw"})
    panel = panel.sort_values(["code", "date"]).reset_index(drop=True)
    # 信号价：后复权收盘价。与未复权 close * adj_factor 等价。
    panel["close_adj"] = panel["close_hfq"]
    return panel


def load_benchmark(start: str, end: str) -> pd.Series:
    """沪深300价格指数收盘价，只作基准。"""
    qlib.init(provider_uri=str(QLIB_DATA), region="cn")
    raw = D.features(["sh000300"], ["$close"], start_time=start, end_time=end, freq="day")
    s = raw.iloc[:, 0].copy()
    s.index = pd.to_datetime(s.index.get_level_values("datetime")).normalize()
    s.name = "close"
    return s.sort_index()


def _max_consecutive_missing(present: Sequence[bool]) -> int:
    """计算布尔序列中连续 False 的最长长度。"""
    best = cur = 0
    for ok in present:
        if ok:
            cur = 0
        else:
            cur += 1
            best = max(best, cur)
    return best


def run_c0(panel: pd.DataFrame, calendar: Sequence[pd.Timestamp], bench: pd.Series) -> Tuple[pd.DataFrame, pd.DataFrame, bool]:
    """C0：核对 10 只 ETF 与基准覆盖、可交易占比、复权因子。"""
    win_days = [d for d in calendar if pd.Timestamp(RESEARCH_START) <= d <= pd.Timestamp(RESEARCH_END)]
    win_set = set(win_days)
    rows = []
    missing_rows = []
    unexplained = []

    for code in CODES:
        sub = panel[panel["code"] == code].copy()
        sub = sub[(sub["date"] >= pd.Timestamp(LOAD_START)) & (sub["date"] <= pd.Timestamp(RESEARCH_END))]
        in_win = sub[sub["date"].isin(win_set)].copy()
        present_dates = set(in_win["date"])
        present_flags = [d in present_dates for d in win_days]
        tradable = in_win[
            (in_win["open_raw"] > 0) & (in_win["close_raw"] > 0) & (in_win["vol"] > 0)
        ]
        n_trade_days = int(in_win["date"].nunique())
        n_tradable = int(tradable["date"].nunique())
        tradable_ratio = n_tradable / len(win_days) if win_days else 0.0
        adj = in_win["adj_factor"]
        adj_ok = bool(adj.notna().all() and (adj > 0).all()) if len(in_win) else False

        # 复权跳变：后复权收益应连续。跳变日若后复权涨跌幅绝对值超过 20%，记无法解释。
        chk = sub.dropna(subset=["close_hfq", "adj_factor"]).sort_values("date")
        if len(chk) >= 2:
            adj_chg = chk["adj_factor"].pct_change()
            hfq_chg = chk["close_hfq"].pct_change()
            jump = chk.loc[adj_chg.abs() > 0.01, ["date", "adj_factor", "close_raw", "close_hfq"]].copy()
            jump["adj_chg"] = adj_chg[adj_chg.abs() > 0.01].values
            jump["hfq_chg"] = hfq_chg[adj_chg.abs() > 0.01].values
            for rec in jump.itertuples(index=False):
                kind = "split" if abs(float(rec.adj_chg)) >= SPLIT_ADJ_THRESHOLD else "dividend_like"
                if abs(float(rec.hfq_chg)) > 0.20:
                    unexplained.append(
                        {
                            "code": code,
                            "date": _ymd(rec.date),
                            "adj_chg": float(rec.adj_chg),
                            "hfq_chg": float(rec.hfq_chg),
                            "kind": "unexplained",
                        }
                    )
                    kind = "unexplained"
                missing_rows.append(
                    {
                        "code": code,
                        "event_date": _ymd(rec.date),
                        "event_type": kind,
                        "adj_factor": float(rec.adj_factor),
                        "adj_chg": float(rec.adj_chg),
                        "hfq_chg": float(rec.hfq_chg),
                    }
                )

        fail = []
        if n_trade_days == 0:
            fail.append("no_bars_in_window")
        if tradable_ratio < TRADABLE_RATIO_MIN:
            fail.append(f"tradable_ratio={tradable_ratio:.6f}<0.95")
        if not adj_ok:
            fail.append("adj_factor_invalid")
        if any(x["code"] == code and x["kind"] == "unexplained" for x in unexplained):
            fail.append("unexplained_adj_jump")
        # 后复权价必须能由未复权价 * adj_factor 还原。
        recon = in_win.dropna(subset=["close_raw", "close_hfq", "adj_factor"])
        if len(recon):
            max_abs = float((recon["close_hfq"] - recon["close_raw"] * recon["adj_factor"]).abs().max())
            if max_abs > 1e-8:
                fail.append(f"hfq_reconstruct_maxabs={max_abs}")
        else:
            fail.append("cannot_reconstruct_hfq")

        for d in win_days:
            if d not in present_dates:
                missing_rows.append(
                    {
                        "code": code,
                        "event_date": _ymd(d),
                        "event_type": "missing_bar",
                        "adj_factor": np.nan,
                        "adj_chg": np.nan,
                        "hfq_chg": np.nan,
                    }
                )

        rows.append(
            {
                "code": code,
                "name": NAMES[code],
                "first_date": _ymd(in_win["date"].min()) if n_trade_days else "",
                "last_date": _ymd(in_win["date"].max()) if n_trade_days else "",
                "n_trade_days": n_trade_days,
                "n_tradable_days": n_tradable,
                "tradable_ratio": tradable_ratio,
                "max_consecutive_missing": _max_consecutive_missing(present_flags),
                "adj_factor_min": float(adj.min()) if len(adj) else np.nan,
                "adj_factor_max": float(adj.max()) if len(adj) else np.nan,
                "pass_flag": len(fail) == 0,
                "fail_reason": ";".join(fail),
            }
        )

    bench_win = bench.reindex(win_days)
    bench_ok = bool(bench_win.notna().all() and (bench_win > 0).all() and len(bench_win) == len(win_days))
    check = pd.DataFrame(rows)
    events = pd.DataFrame(missing_rows)
    passed = bool(check["pass_flag"].all() and bench_ok)
    check.attrs["bench_ok"] = bench_ok
    check.attrs["bench_n"] = int(bench_win.notna().sum())
    check.attrs["window_n"] = len(win_days)
    check.attrs["unexplained"] = unexplained
    return check, events, passed


def month_end_signal_dates(calendar: Sequence[pd.Timestamp]) -> List[pd.Timestamp]:
    """每月最后一个交易日。首次 2017-01，末次 2026-11。"""
    return period_end_signal_dates(calendar, "M")


def period_end_signal_dates(calendar: Sequence[pd.Timestamp], freq: str) -> List[pd.Timestamp]:
    """按调仓频率取周期最后一个交易日。

    M=月度，首次 2017-01、末次 2026-11；
    Q=季度，取 3/6/9/12 月最后一个交易日，且信号日落在 2017-01 至 2026-11。
    """
    days = [d for d in calendar if pd.Timestamp("2017-01-01") <= d <= pd.Timestamp("2026-11-30")]
    if freq == "M":
        by_key: Dict[str, pd.Timestamp] = {}
        for d in days:
            by_key[d.strftime("%Y-%m")] = d
        return [by_key[k] for k in sorted(by_key)]
    if freq == "Q":
        by_key = {}
        for d in days:
            q = (d.month - 1) // 3 + 1
            by_key[f"{d.year}-Q{q}"] = d
        # 只保留季度末月真正收在该季的日期。
        out = []
        for k in sorted(by_key):
            d = by_key[k]
            if d.month in (3, 6, 9, 12):
                out.append(d)
        return out
    raise ValueError(f"unsupported freq={freq}")


def next_trade_day(calendar: Sequence[pd.Timestamp], day: pd.Timestamp) -> Optional[pd.Timestamp]:
    """信号日的下一交易日。"""
    for d in calendar:
        if d > day:
            return d
    return None


def build_signals(
    panel: pd.DataFrame,
    calendar: Sequence[pd.Timestamp],
    mom_win: int = MOM_WIN,
    ma_win: int = MA_WIN,
    topn: int = TOPN,
    freq: str = "M",
) -> pd.DataFrame:
    """按调仓周期计算动量、均线、入选、排名和目标权重。"""
    cal = list(calendar)
    cal_index = {d: i for i, d in enumerate(cal)}
    close_map = {
        code: panel[panel["code"] == code].set_index("date")["close_adj"].sort_index()
        for code in CODES
    }
    target_w = 1.0 / float(topn)
    rows = []
    for sig in period_end_signal_dates(calendar, freq):
        i = cal_index[sig]
        cand = []
        feat = {}
        for code in CODES:
            series = close_map[code]
            close_t = float(series[sig]) if sig in series.index and np.isfinite(series[sig]) else np.nan
            ma_v = np.nan
            ret_v = np.nan
            reason = []
            if not np.isfinite(close_t) or close_t <= 0:
                reason.append("close_adj_missing")
            if i < ma_win - 1:
                reason.append("ma_window_missing")
            else:
                window_days = cal[i - (ma_win - 1) : i + 1]
                vals = [float(series[d]) if d in series.index else np.nan for d in window_days]
                if len(vals) == ma_win and all(np.isfinite(v) and v > 0 for v in vals):
                    ma_v = float(np.mean(vals))
                else:
                    reason.append("ma_invalid")
            if i < mom_win:
                reason.append("ret_window_missing")
            else:
                d0 = cal[i - mom_win]
                close_0 = float(series[d0]) if d0 in series.index and np.isfinite(series[d0]) else np.nan
                if np.isfinite(close_t) and close_t > 0 and np.isfinite(close_0) and close_0 > 0:
                    ret_v = close_t / close_0 - 1.0
                else:
                    reason.append("ret_invalid")
            eligible = bool(
                np.isfinite(ret_v)
                and ret_v > 0
                and np.isfinite(ma_v)
                and np.isfinite(close_t)
                and close_t > ma_v
            )
            if not eligible and not reason:
                if not (np.isfinite(ret_v) and ret_v > 0):
                    reason.append("ret_not_positive")
                if not (np.isfinite(close_t) and np.isfinite(ma_v) and close_t > ma_v):
                    reason.append("close_not_above_ma")
            feat[code] = {
                "close_adj": close_t,
                "ma60": ma_v,
                "ret120": ret_v,
                "eligible": eligible,
                "reason": "ok" if eligible else ";".join(reason) if reason else "not_eligible",
            }
            if eligible:
                cand.append(code)
        cand_sorted = sorted(cand, key=lambda c: (-feat[c]["ret120"], c))
        selected = cand_sorted[:topn]
        rank_map = {c: r + 1 for r, c in enumerate(cand_sorted)}
        k = len(selected)
        for code in CODES:
            chosen = code in selected
            rows.append(
                {
                    "signal_date": _ymd(sig),
                    "code": code,
                    "name": NAMES[code],
                    "close_adj": feat[code]["close_adj"],
                    "ma60": feat[code]["ma60"],
                    "ret120": feat[code]["ret120"],
                    "eligible": feat[code]["eligible"],
                    "rank": rank_map.get(code, np.nan),
                    "target_weight": target_w if chosen else 0.0,
                    "reason": "selected" if chosen else feat[code]["reason"] if not feat[code]["eligible"] else f"eligible_not_top{topn}",
                    "n_selected": k,
                }
            )
    return pd.DataFrame(rows)


def _commission(notional: float, comm_rate: float = COMM_RATE, min_comm: float = MIN_COMM) -> float:
    """单边佣金：按费率计算，并套最低佣金。费率为 0 时不收最低佣金。"""
    if notional <= 0 or comm_rate <= 0:
        return 0.0
    return max(comm_rate * notional, min_comm)


def _is_tradable(row: Optional[pd.Series]) -> bool:
    """执行日可交易：open>0 且 vol>0 且价格有限。"""
    if row is None:
        return False
    op = float(row["open_raw"]) if pd.notna(row["open_raw"]) else np.nan
    vol = float(row["vol"]) if pd.notna(row["vol"]) else np.nan
    return bool(np.isfinite(op) and op > 0 and np.isfinite(vol) and vol > 0)


class Book:
    """单账户：现金 + 整手持仓 + 买入日复权因子。"""

    def __init__(self, cash: float) -> None:
        self.cash = float(cash)
        self.qty: Dict[str, int] = {c: 0 for c in CODES}
        self.adj_buy: Dict[str, float] = {c: np.nan for c in CODES}
        self.last_close: Dict[str, float] = {c: np.nan for c in CODES}
        self.last_adj: Dict[str, float] = {c: np.nan for c in CODES}

    def apply_split_if_needed(self, code: str, adj_today: float) -> bool:
        """份额拆分/合并日调整股数和买入因子，使市值连续。返回是否发生调整。"""
        if self.qty[code] <= 0:
            return False
        prev = self.last_adj[code]
        if not (np.isfinite(prev) and prev > 0 and np.isfinite(adj_today) and adj_today > 0):
            return False
        ratio = adj_today / prev
        if abs(ratio - 1.0) < SPLIT_ADJ_THRESHOLD:
            return False
        new_qty = int(round(self.qty[code] * ratio))
        self.qty[code] = max(new_qty, 0)
        if np.isfinite(self.adj_buy[code]):
            self.adj_buy[code] = float(self.adj_buy[code] * ratio)
        return True

    def mark_value(self, code: str, price_raw: float, adj_today: float) -> float:
        """总收益口径市值 = qty * 未复权价 * adj_t / adj_buy。"""
        q = self.qty[code]
        if q <= 0:
            return 0.0
        adj_buy = self.adj_buy[code]
        if not (np.isfinite(price_raw) and price_raw > 0 and np.isfinite(adj_today) and adj_today > 0 and np.isfinite(adj_buy) and adj_buy > 0):
            # 缺价时回退到最近收盘。
            price_raw = self.last_close[code]
            adj_today = self.last_adj[code]
        if not (np.isfinite(price_raw) and price_raw > 0 and np.isfinite(adj_today) and adj_today > 0 and np.isfinite(adj_buy) and adj_buy > 0):
            return 0.0
        return float(q * price_raw * adj_today / adj_buy)

    def equity_at_open(self, bars: Dict[str, Optional[pd.Series]]) -> float:
        """调仓前权益：现金 + 可交易持仓按开盘总收益估值 + 不可交易持仓按最近收盘。"""
        total = self.cash
        for code in CODES:
            if self.qty[code] <= 0:
                continue
            bar = bars.get(code)
            if _is_tradable(bar):
                total += self.mark_value(code, float(bar["open_raw"]), float(bar["adj_factor"]))
            else:
                total += self.mark_value(code, self.last_close[code], self.last_adj[code])
        return float(total)

    def equity_at_close(self, bars: Dict[str, Optional[pd.Series]]) -> Tuple[float, float]:
        """日终权益与持仓市值。"""
        mv = 0.0
        for code in CODES:
            if self.qty[code] <= 0:
                continue
            bar = bars.get(code)
            if bar is not None and pd.notna(bar["close_raw"]) and float(bar["close_raw"]) > 0 and pd.notna(bar["adj_factor"]):
                px = float(bar["close_raw"])
                adj = float(bar["adj_factor"])
                self.last_close[code] = px
                self.last_adj[code] = adj
                mv += self.mark_value(code, px, adj)
            else:
                mv += self.mark_value(code, self.last_close[code], self.last_adj[code])
        return float(self.cash + mv), float(mv)


def run_backtest(
    panel: pd.DataFrame,
    signals: pd.DataFrame,
    calendar: Sequence[pd.Timestamp],
    bench: pd.Series,
    comm_rate: float = COMM_RATE,
    min_comm: float = MIN_COMM,
    slippage: float = SLIPPAGE,
    freq: str = "M",
) -> Dict[str, Any]:
    """按冻结规则做再平衡回测。"""
    research_days = [d for d in calendar if pd.Timestamp(RESEARCH_START) <= d <= pd.Timestamp(RESEARCH_END)]
    panel_idx = panel.set_index(["date", "code"]).sort_index()
    sig_dates = period_end_signal_dates(calendar, freq)
    exec_map: Dict[pd.Timestamp, pd.Timestamp] = {}
    target_map: Dict[pd.Timestamp, Dict[str, float]] = {}
    rank_map: Dict[pd.Timestamp, List[str]] = {}
    for sig in sig_dates:
        exe = next_trade_day(calendar, sig)
        if exe is None or exe > pd.Timestamp(RESEARCH_END):
            continue
        exec_map[exe] = sig
        sub = signals[signals["signal_date"] == _ymd(sig)]
        target_map[exe] = {r.code: float(r.target_weight) for r in sub.itertuples(index=False)}
        chosen = sub[sub["target_weight"] > 0].sort_values(["rank", "code"])
        rank_map[exe] = chosen["code"].tolist()

    book = Book(INITIAL_CASH)
    trades: List[Dict[str, Any]] = []
    positions: List[Dict[str, Any]] = []
    navs: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []
    n_rebalance = 0
    split_adjust_count = 0
    bench0 = float(bench.loc[pd.Timestamp(RESEARCH_START)])
    prev_nav = INITIAL_CASH
    peak = INITIAL_CASH

    def bars_on(day: pd.Timestamp) -> Dict[str, Optional[pd.Series]]:
        out: Dict[str, Optional[pd.Series]] = {}
        for code in CODES:
            key = (day, code)
            out[code] = panel_idx.loc[key] if key in panel_idx.index else None
        return out

    for day in research_days:
        bars = bars_on(day)
        # 先处理份额拆分，再交易/估值。
        for code in CODES:
            bar = bars[code]
            if bar is not None and pd.notna(bar["adj_factor"]):
                if book.apply_split_if_needed(code, float(bar["adj_factor"])):
                    split_adjust_count += 1
                    events.append({"date": _ymd(day), "code": code, "event": "split_adjust"})

        if day in exec_map:
            n_rebalance += 1
            sig = exec_map[day]
            equity = book.equity_at_open(bars)
            targets = target_map[day]
            # 先卖：不在目标内的全部卖出；超配的减到目标整手。
            sell_order = sorted(CODES)
            for code in sell_order:
                bar = bars[code]
                tgt_w = float(targets.get(code, 0.0))
                if book.qty[code] <= 0:
                    continue
                if not _is_tradable(bar):
                    events.append({"date": _ymd(day), "code": code, "event": "skipped_sell"})
                    continue
                open_px = float(bar["open_raw"])
                adj = float(bar["adj_factor"])
                if tgt_w <= 0:
                    # 清仓卖出全部份额，含拆分后可能出现的零股。
                    sell_qty = int(book.qty[code])
                else:
                    tgt_val = equity * tgt_w
                    tgt_qty = int(np.floor(tgt_val / open_px / LOT) * LOT)
                    sell_qty = int(book.qty[code] - tgt_qty) if book.qty[code] > tgt_qty else 0
                    # 减仓按 100 份整手向下取整；不足 1 手不卖。
                    sell_qty = int(np.floor(sell_qty / LOT) * LOT) if sell_qty >= LOT else 0
                if sell_qty <= 0:
                    continue
                sell_px = open_px * (1.0 - slippage)
                gross = sell_qty * sell_px
                comm = _commission(gross, comm_rate, min_comm)
                slip_cost = sell_qty * open_px * slippage
                book.cash += gross - comm
                book.qty[code] -= sell_qty
                if book.qty[code] <= 0:
                    book.qty[code] = 0
                    book.adj_buy[code] = np.nan
                trades.append(
                    {
                        "trade_date": _ymd(day),
                        "signal_date": _ymd(sig),
                        "code": code,
                        "side": "sell",
                        "price_unadj_open": open_px,
                        "adj_factor": adj,
                        "qty": sell_qty,
                        "gross_amount": gross,
                        "slippage_cost": slip_cost,
                        "commission": comm,
                        "cash_after": book.cash,
                    }
                )

            # 后买：按信号排名，现金不够就减手。
            buy_order = rank_map.get(day, [])
            for code in buy_order:
                bar = bars[code]
                tgt_w = float(targets.get(code, 0.0))
                if tgt_w <= 0:
                    continue
                if not _is_tradable(bar):
                    events.append({"date": _ymd(day), "code": code, "event": "skipped_buy"})
                    continue
                open_px = float(bar["open_raw"])
                adj = float(bar["adj_factor"])
                tgt_val = equity * tgt_w
                buy_px = open_px * (1.0 + slippage)
                desired = int(np.floor(tgt_val / buy_px / LOT) * LOT)
                need = desired - int(book.qty[code])
                if need < LOT:
                    continue
                # 现金不足时逐手减少，禁止负现金。
                qty = need
                while qty >= LOT:
                    gross = qty * buy_px
                    comm = _commission(gross, comm_rate, min_comm)
                    if book.cash + 1e-9 >= gross + comm:
                        break
                    qty -= LOT
                if qty < LOT:
                    events.append({"date": _ymd(day), "code": code, "event": "unfilled_buy"})
                    continue
                gross = qty * buy_px
                comm = _commission(gross, comm_rate, min_comm)
                slip_cost = qty * open_px * slippage
                # 加仓后用份额加权更新买入复权因子。
                old_qty = int(book.qty[code])
                if old_qty > 0 and np.isfinite(book.adj_buy[code]):
                    book.adj_buy[code] = (old_qty * book.adj_buy[code] + qty * adj) / (old_qty + qty)
                else:
                    book.adj_buy[code] = adj
                book.qty[code] = old_qty + qty
                book.cash -= gross + comm
                trades.append(
                    {
                        "trade_date": _ymd(day),
                        "signal_date": _ymd(sig),
                        "code": code,
                        "side": "buy",
                        "price_unadj_open": open_px,
                        "adj_factor": adj,
                        "qty": qty,
                        "gross_amount": gross,
                        "slippage_cost": slip_cost,
                        "commission": comm,
                        "cash_after": book.cash,
                    }
                )

        nav, mv = book.equity_at_close(bars)
        peak = max(peak, nav)
        bclose = float(bench.loc[day]) if day in bench.index else np.nan
        navs.append(
            {
                "date": _ymd(day),
                "nav": nav,
                "cash": book.cash,
                "market_value": mv,
                "daily_return": nav / prev_nav - 1.0,
                "benchmark_nav": bclose / bench0 if np.isfinite(bclose) and bench0 > 0 else np.nan,
                "benchmark_return": np.nan,  # 下一轮再填，避免首日无前值
                "drawdown": nav / peak - 1.0,
                "holdings_count": int(sum(1 for c in CODES if book.qty[c] > 0)),
                "cash_ratio": float(book.cash / nav) if nav > 0 else np.nan,
            }
        )
        held_n = 0
        for code in CODES:
            if book.qty[code] <= 0:
                continue
            held_n += 1
            bar = bars[code]
            close_u = float(bar["close_raw"]) if bar is not None and pd.notna(bar["close_raw"]) else book.last_close[code]
            adj = float(bar["adj_factor"]) if bar is not None and pd.notna(bar["adj_factor"]) else book.last_adj[code]
            mv_i = book.mark_value(code, close_u, adj)
            positions.append(
                {
                    "date": _ymd(day),
                    "code": code,
                    "qty": int(book.qty[code]),
                    "close_unadj": close_u,
                    "adj_factor": adj,
                    "market_value_adj": mv_i,
                    "weight": mv_i / nav if nav > 0 else np.nan,
                    "cash": book.cash,
                }
            )
        if held_n == 0:
            # 空仓日也落一行，保证 positions_daily 非空且可勾稽。
            positions.append(
                {
                    "date": _ymd(day),
                    "code": "CASH",
                    "qty": 0,
                    "close_unadj": np.nan,
                    "adj_factor": np.nan,
                    "market_value_adj": 0.0,
                    "weight": 0.0,
                    "cash": book.cash,
                }
            )
        prev_nav = nav

    nav_df = pd.DataFrame(navs)
    nav_df["benchmark_return"] = nav_df["benchmark_nav"].pct_change()
    nav_df.loc[0, "benchmark_return"] = 0.0
    return {
        "trades": pd.DataFrame(trades),
        "positions": pd.DataFrame(positions),
        "nav": nav_df,
        "n_rebalance": n_rebalance,
        "final_cash": book.cash,
        "final_qty": dict(book.qty),
        "events": pd.DataFrame(events),
        "split_adjust_count": split_adjust_count,
    }


def summarize(nav: pd.DataFrame, trades: pd.DataFrame, positions: pd.DataFrame, n_rebalance: int) -> pd.DataFrame:
    """由日净值复算 summary 指标。"""
    rets = nav["daily_return"].iloc[1:]  # 首日收益记 0，年化用其后的日收益
    n = int(len(rets))
    final_nav = float(nav["nav"].iloc[-1])
    total_return = final_nav / INITIAL_CASH - 1.0
    annualized = (final_nav / INITIAL_CASH) ** (252.0 / n) - 1.0 if n > 0 else np.nan
    vol = float(rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 else np.nan
    sharpe = float(rets.mean() / rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 and rets.std(ddof=1) > 0 else np.nan
    max_dd = float(nav["drawdown"].min())
    calmar = float(annualized / abs(max_dd)) if np.isfinite(annualized) and max_dd < 0 else np.nan
    # 换手：各笔成交额绝对值之和 / 平均净值。
    turnover = float(trades["gross_amount"].sum() / nav["nav"].mean()) if len(trades) else 0.0
    held = positions[positions["code"] != "CASH"]
    avg_holdings = float(held.groupby("date")["code"].nunique().reindex(nav["date"]).fillna(0).mean())
    cash_ratio_avg = float((nav["cash"] / nav["nav"]).mean())
    row = {
        "start_date": RESEARCH_START,
        "end_date": RESEARCH_END,
        "initial_cash": INITIAL_CASH,
        "final_nav": final_nav,
        "total_return": total_return,
        "annualized_return": annualized,
        "annual_vol": vol,
        "max_drawdown": max_dd,
        "sharpe": sharpe,
        "calmar": calmar,
        "turnover": turnover,
        "n_trades": int(len(trades)),
        "n_rebalance": int(n_rebalance),
        "avg_holdings": avg_holdings,
        "cash_ratio_avg": cash_ratio_avg,
        "benchmark_total_return": float(nav["benchmark_nav"].iloc[-1] - 1.0),
    }
    return pd.DataFrame([row])


def audit_execution(nav: pd.DataFrame, trades: pd.DataFrame, positions: pd.DataFrame, signals: pd.DataFrame) -> Dict[str, Any]:
    """勾稽现金、负现金、越界标的、权重上限。"""
    issues = []
    if (nav["cash"] < -1e-6).any():
        issues.append("negative_cash")
    traded_codes = set(trades["code"].unique()) if len(trades) else set()
    if traded_codes - set(CODES):
        issues.append("traded_outside_universe")
    # 调仓日收盘权重允许整手误差；日常漂移只记录最大值。
    held = positions[positions["code"] != "CASH"]
    max_w = float(held["weight"].max()) if len(held) else 0.0
    recon = []
    for rec in nav.itertuples(index=False):
        day_pos = positions[positions["date"] == rec.date]
        mv = float(day_pos["market_value_adj"].sum())
        cash = float(day_pos["cash"].iloc[0])
        recon.append(abs((cash + mv) - float(rec.nav)))
    max_recon = float(max(recon) if recon else 0.0)
    if max_recon > 1e-4:
        issues.append(f"nav_recon_maxabs={max_recon}")
    # 信号不得使用未来：每月信号日必须是当月最后交易日。
    return {
        "issues": issues,
        "max_weight": max_w,
        "nav_recon_maxabs": max_recon,
        "min_cash": float(nav["cash"].min()),
        "n_signal_dates": int(signals["signal_date"].nunique()),
        "n_selected_zero": int((signals.groupby("signal_date")["target_weight"].sum() == 0).sum()),
    }


def write_report(c0: pd.DataFrame, summary: pd.DataFrame, audit: Dict[str, Any], c0_pass: bool, forward_untouched: bool) -> None:
    """写本地 REPORT / gate，供 Cursor 侧核验。"""
    s = summary.iloc[0].to_dict() if len(summary) else {}
    status = "PASS" if c0_pass and not audit.get("issues") else "FAIL"
    lines = [
        f"# {PACKAGE}",
        "",
        "## Gate",
        f"- status: {status}",
        f"- c0_pass: {c0_pass}",
        f"- execution_issues: {audit.get('issues')}",
        "- Paper: NO",
        "- Live: NO",
        f"- forward_untouched: {forward_untouched}",
        "",
        "## 冻结规格摘要",
        "- 10 只固定 ETF，月度调仓，允许空仓",
        "- 信号：每月最后交易日收盘；ret120>0 且 close_adj>MA60；最多 3 只，每只目标权重 1/3",
        "- 成交：下一交易日未复权开盘，先卖后买，100 份整手",
        "- 费用：佣金 0.025% 最低 5 元；滑点 0.05%；印花税 0",
        f"- 区间：{RESEARCH_START} ~ {RESEARCH_END}；初始资金 {INITIAL_CASH:.0f}",
        "- 信号价：后复权 close；估值：qty * 未复权价 * adj_t / adj_buy",
        "",
        "## 关键数字",
    ]
    if s:
        for k in [
            "final_nav",
            "total_return",
            "annualized_return",
            "annual_vol",
            "max_drawdown",
            "sharpe",
            "calmar",
            "turnover",
            "n_trades",
            "n_rebalance",
            "avg_holdings",
            "cash_ratio_avg",
            "benchmark_total_return",
        ]:
            lines.append(f"- {k}: {s.get(k)}")
    lines.extend(
        [
            "",
            "## C0",
            f"- bench_ok: {c0.attrs.get('bench_ok')}",
            f"- window_n: {c0.attrs.get('window_n')}",
        ]
    )
    for rec in c0.itertuples(index=False):
        lines.append(
            f"- {rec.code}: tradable_ratio={rec.tradable_ratio:.6f} pass={rec.pass_flag} reason={rec.fail_reason}"
        )
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_json(
        OUT / "gate.json",
        {
            "package": PACKAGE,
            "status": status,
            "c0_pass": c0_pass,
            "execution_issues": audit.get("issues"),
            "paper": "NO",
            "live": "NO",
            "forward_untouched": forward_untouched,
            "summary": s,
            "audit": audit,
        },
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fwd_before = snapshot_forward()
    calendar = load_calendar()
    panel = load_etf_panel()
    bench = load_benchmark(RESEARCH_START, RESEARCH_END)
    c0, events, c0_pass = run_c0(panel, calendar, bench)
    c0.to_csv(OUT / "data_check.csv", index=False)
    events.to_csv(OUT / "data_check_events.csv", index=False)
    if not c0_pass:
        fwd_after = snapshot_forward()
        write_report(c0, pd.DataFrame(), {"issues": ["c0_failed"]}, False, fwd_before == fwd_after)
        _write_json(
            OUT / "run_meta.json",
            {
                "c0_pass": False,
                "forward_untouched": fwd_before == fwd_after,
                "paper": "NO",
                "live": "NO",
            },
        )
        print("C0 FAIL")
        print(c0.to_string(index=False))
        return

    signals = build_signals(panel, calendar)
    result = run_backtest(panel, signals, calendar, bench)
    summary = summarize(result["nav"], result["trades"], result["positions"], result["n_rebalance"])
    audit = audit_execution(result["nav"], result["trades"], result["positions"], signals)

    signals.to_csv(OUT / "signals_monthly.csv", index=False)
    result["trades"].to_csv(OUT / "trades.csv", index=False)
    result["positions"].to_csv(OUT / "positions_daily.csv", index=False)
    result["nav"].to_csv(OUT / "nav_daily.csv", index=False)
    summary.to_csv(OUT / "summary.csv", index=False)

    fwd_after = snapshot_forward()
    forward_untouched = fwd_before == fwd_after
    write_report(c0, summary, audit, True, forward_untouched)
    _write_json(
        OUT / "run_meta.json",
        {
            "c0_pass": True,
            "forward_untouched": forward_untouched,
            "paper": "NO",
            "live": "NO",
            "n_trades": int(len(result["trades"])),
            "n_rebalance": int(result["n_rebalance"]),
            "audit": audit,
            "summary": summary.iloc[0].to_dict(),
        },
    )
    print("C0 PASS")
    print(summary.to_string(index=False))
    print("audit", audit)
    print("forward_untouched", forward_untouched)


if __name__ == "__main__":
    main()
