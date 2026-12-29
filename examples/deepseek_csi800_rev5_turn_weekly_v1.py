# -*- coding: utf-8 -*-
"""DeepSeek 冻结规格 FZ-2026-12-20-V1：CSI800 周频短期反转—换手回落只做多。

只按 DeepSeek 已锁定口径执行历史研究回测，不改窗口、TopK、持有期、成本和门槛。
Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
OUT_DIR = (
    Path(__file__).resolve().parent
    / "factor_lab_output"
    / "DeepSeek_CSI800_REV5_TURN_WEEKLY_v1"
)
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)
FORWARD_BEFORE = Path("/tmp/forward_sha256_before_rev5.json")

# 冻结切分：预热不算交易，样本内外净值分别归一。
WARMUP_START, WARMUP_END = "2009-01-05", "2009-12-31"
IS_START, IS_END = "2010-01-04", "2019-12-31"
OOS_START, OOS_END = "2020-01-02", "2026-11-12"
PANEL_END = "2026-11-12"
INIT_CASH = 1_000_000.0
TOPK = 20
TARGET_WEIGHT = 0.05
LOT = 100
BUY_COMM = 0.0005
SELL_COMM = 0.0005
MIN_COMM = 5.0
STAMP_CUTOFF = "2023-08-28"
STAMP_OLD = 0.001
STAMP_NEW = 0.0005
AMOUNT_MIN = 50_000_000.0
LISTING_MIN = 120
Z_EPS = 1e-12
IC_MIN_N = 5


def sha256_file(path: Path) -> str:
    """计算单文件 sha256，用于核对 Forward 是否被改写。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> dict:
    """记录 EP Forward 目录内全部文件哈希。"""
    files = sorted(p for p in FORWARD_ROOT.rglob("*") if p.is_file())
    items = []
    root_h = hashlib.sha256()
    for p in files:
        digest = sha256_file(p)
        items.append({"rel": str(p.relative_to(FORWARD_ROOT)), "sha256": digest, "size": p.stat().st_size})
        root_h.update(digest.encode())
    return {
        "root": str(FORWARD_ROOT),
        "nfiles": len(files),
        "root_sha256": root_h.hexdigest(),
        "files": items,
    }


def load_calendar() -> list[str]:
    """读取 Qlib 交易日历，研究截止原始面板末日。"""
    dates = [
        line.strip()
        for line in (QLIB_ROOT / "calendars" / "day.txt").read_text().splitlines()
        if line.strip()
    ]
    return [d for d in dates if "2008-01-02" <= d <= PANEL_END]


def load_csi800_intervals() -> dict[str, list[tuple[str, str]]]:
    """读取 CSI800 PIT 调入调出区间。"""
    out: dict[str, list[tuple[str, str]]] = {}
    for line in (QLIB_ROOT / "instruments" / "csi800.txt").read_text().splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 3:
            continue
        code, start, end = parts[0], parts[1], parts[2]
        out.setdefault(code, []).append((start, end))
    return out


def in_csi800(intervals: dict[str, list[tuple[str, str]]], code: str, date: str) -> bool:
    """判断某日是否属于 CSI800 PIT 成分。"""
    spans = intervals.get(code)
    if not spans:
        return False
    for start, end in spans:
        if start <= date <= end:
            return True
    return False


def load_daily_panel(dates: list[str]) -> pd.DataFrame:
    """读取原始日线面板；价格未复权，成交额单位为元。"""
    years = range(2008, 2027)
    cols = [
        "qlib_code",
        "日期",
        "开盘价",
        "最高价",
        "最低价",
        "收盘价",
        "成交量(股)",
        "成交额(元)",
        "换手率(%)",
        "停牌标记",
        "复权因子(后)",
        "涨停价",
        "跌停价",
        "首发上市日",
    ]
    frames = []
    date_set = set(dates)
    for year in years:
        year_dir = PANEL_ROOT / "daily" / f"year={year}"
        if not year_dir.exists():
            continue
        for part in sorted(year_dir.glob("*.parquet")):
            df = pd.read_parquet(part, columns=cols)
            df = df[df["日期"].isin(date_set)]
            frames.append(df)
    panel = pd.concat(frames, ignore_index=True)
    panel = panel.rename(
        columns={
            "qlib_code": "code",
            "日期": "date",
            "开盘价": "open",
            "最高价": "high",
            "最低价": "low",
            "收盘价": "close",
            "成交量(股)": "volume",
            "成交额(元)": "amount",
            "换手率(%)": "turnover",
            "停牌标记": "suspend",
            "复权因子(后)": "factor",
            "涨停价": "limit_up",
            "跌停价": "limit_down",
            "首发上市日": "ipo_date",
        }
    )
    panel["date"] = panel["date"].astype(str)
    panel["ipo_date"] = panel["ipo_date"].astype(str)
    panel = panel.drop_duplicates(["code", "date"], keep="last")
    return panel


def load_name_changes() -> pd.DataFrame:
    """读取历史名称变更表，供 T 日还原 PIT 简称。"""
    df = pd.read_parquet(PANEL_ROOT / "security_events" / "name_changes.parquet")
    df = df.rename(
        columns={
            "qlib_code": "code",
            "变更日期": "change_date",
            "公告日期": "announce_date",
            "证券简称": "name",
        }
    )
    df["change_date"] = df["change_date"].astype(str)
    df["announce_date"] = df["announce_date"].astype(str)
    df["name"] = df["name"].astype(str)
    df = df.sort_values(["code", "change_date", "announce_date"])
    return df[["code", "change_date", "announce_date", "name"]]


def build_pit_names(name_df: pd.DataFrame, codes: list[str], dates: list[str]) -> dict[tuple[str, str], str]:
    """按公告日期<=T 且 变更日期<=T，取变更日期、公告日期排序后的最后一条简称。"""
    by_code: dict[str, list[tuple[str, str, str]]] = {}
    for rec in name_df.itertuples(index=False):
        by_code.setdefault(rec.code, []).append((rec.change_date, rec.announce_date, rec.name))
    out: dict[tuple[str, str], str] = {}
    for code in codes:
        rows = by_code.get(code, [])
        if not rows:
            continue
        # 每个交易日只保留截至当日已生效的最后简称，避免对每条记录全表重扫。
        active: list[tuple[str, str, str]] = []
        ptr = 0
        rows_by_announce = sorted(rows, key=lambda x: (x[1], x[0]))
        for date in dates:
            while ptr < len(rows_by_announce) and rows_by_announce[ptr][1] <= date:
                active.append(rows_by_announce[ptr])
                ptr += 1
            chosen = ""
            chosen_key = ("", "")
            for change_date, announce_date, name in active:
                if change_date <= date:
                    key = (change_date, announce_date)
                    if key >= chosen_key:
                        chosen_key = key
                        chosen = name
            if chosen:
                out[(code, date)] = chosen
    return out


def week_end_dates(dates: list[str]) -> list[str]:
    """自然周（周一至周日）内最后一个交易日。"""
    last = {}
    for d in dates:
        ts = pd.Timestamp(d)
        key = (ts.isocalendar().year, ts.isocalendar().week)
        last[key] = d
    return [last[k] for k in sorted(last)]


def stamp_rate(date: str) -> float:
    """卖出印花税：2023-08-28 前 1‰，之后 0.5‰。"""
    return STAMP_OLD if date < STAMP_CUTOFF else STAMP_NEW


def buy_fee(notional: float) -> float:
    """买入佣金，最低 5 元。"""
    if notional <= 0:
        return 0.0
    return max(BUY_COMM * notional, MIN_COMM)


def sell_fee(notional: float, date: str) -> tuple[float, float]:
    """卖出佣金与印花税。"""
    if notional <= 0:
        return 0.0, 0.0
    comm = max(SELL_COMM * notional, MIN_COMM)
    stamp = stamp_rate(date) * notional
    return comm, stamp


def finite_pos(x: float) -> bool:
    """价格/因子有效：有限且大于 0。"""
    return bool(np.isfinite(x) and x > 0)


def annualize(nav_end: float, nav_start: float, n_days: int) -> float:
    """复利年化：(末/初)^(252/交易日数)-1。"""
    if n_days <= 0 or nav_start <= 0 or nav_end <= 0:
        return float("nan")
    return float((nav_end / nav_start) ** (252.0 / n_days) - 1.0)


def max_drawdown(nav: np.ndarray) -> float:
    """日净值最大回撤，取正数。"""
    if nav.size == 0:
        return float("nan")
    peak = np.maximum.accumulate(nav)
    dd = 1.0 - nav / np.where(peak > 0, peak, np.nan)
    return float(np.nanmax(dd))


def sharpe_ratio(rets: np.ndarray) -> float:
    """无风险利率为 0 的年化夏普，标准差 ddof=1。"""
    rets = rets[np.isfinite(rets)]
    if rets.size < 2:
        return float("nan")
    sd = float(np.std(rets, ddof=1))
    if sd <= 0:
        return 0.0
    return float(np.mean(rets) / sd * math.sqrt(252.0))


def info_ratio(excess: np.ndarray) -> float:
    """日超额的年化信息比率，标准差 ddof=1。"""
    excess = excess[np.isfinite(excess)]
    if excess.size < 2:
        return float("nan")
    sd = float(np.std(excess, ddof=1))
    if sd <= 0:
        return 0.0
    return float(np.mean(excess) / sd * math.sqrt(252.0))


def main() -> None:
    """按冻结规格跑完整账本，并写出证据文件。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dates = load_calendar()
    date_index = {d: i for i, d in enumerate(dates)}
    intervals = load_csi800_intervals()
    panel = load_daily_panel(dates)
    name_df = load_name_changes()

    codes = sorted(set(panel["code"].unique()) | set(intervals.keys()))
    code_index = {c: i for i, c in enumerate(codes)}
    n_d, n_c = len(dates), len(codes)

    open_ = np.full((n_d, n_c), np.nan)
    close = np.full((n_d, n_c), np.nan)
    volume = np.full((n_d, n_c), np.nan)
    amount = np.full((n_d, n_c), np.nan)
    turnover = np.full((n_d, n_c), np.nan)
    suspend = np.ones((n_d, n_c), dtype=np.int8)
    factor = np.full((n_d, n_c), np.nan)
    limit_up = np.full((n_d, n_c), np.nan)
    limit_down = np.full((n_d, n_c), np.nan)
    ipo_map: dict[str, str] = {}

    for rec in panel.itertuples(index=False):
        di = date_index.get(rec.date)
        ci = code_index.get(rec.code)
        if di is None or ci is None:
            continue
        open_[di, ci] = rec.open
        close[di, ci] = rec.close
        volume[di, ci] = rec.volume
        amount[di, ci] = rec.amount
        turnover[di, ci] = rec.turnover
        suspend[di, ci] = int(rec.suspend) if pd.notna(rec.suspend) else 1
        factor[di, ci] = rec.factor
        limit_up[di, ci] = rec.limit_up
        limit_down[di, ci] = rec.limit_down
        if rec.code not in ipo_map and isinstance(rec.ipo_date, str) and rec.ipo_date not in {"", "None", "NaT", "nan"}:
            ipo_map[rec.code] = rec.ipo_date[:10]

    # 简称只在周频信号日使用，避免对全部交易日展开 PIT 名称。
    signal_name_dates = [d for d in dates if d in set(week_end_dates(dates)) and IS_START <= d <= OOS_END]
    pit_names = build_pit_names(name_df, codes, signal_name_dates)

    # 最近有效未复权收盘，停牌估值用。
    last_close = np.full((n_d, n_c), np.nan)
    last_adj = np.full((n_d, n_c), np.nan)
    for ci in range(n_c):
        prev_c = np.nan
        prev_a = np.nan
        for di in range(n_d):
            if finite_pos(close[di, ci]) and int(suspend[di, ci]) == 0:
                prev_c = close[di, ci]
                if finite_pos(factor[di, ci]):
                    prev_a = close[di, ci] * factor[di, ci]
            last_close[di, ci] = prev_c
            last_adj[di, ci] = prev_a

    member = np.zeros((n_d, n_c), dtype=bool)
    for code, spans in intervals.items():
        ci = code_index.get(code)
        if ci is None:
            continue
        for start, end in spans:
            # 用日历二分定位区间，避免对每个成分区间扫描全部交易日。
            left = 0
            right = n_d
            while left < right:
                mid = (left + right) // 2
                if dates[mid] < start:
                    left = mid + 1
                else:
                    right = mid
            di = left
            while di < n_d and dates[di] <= end:
                member[di, ci] = True
                di += 1

    week_ends = set(week_end_dates(dates))
    # 样本内从 2010 起才允许调仓；样本外到面板末日。
    signal_dates = [
        d
        for d in dates
        if d in week_ends and IS_START <= d <= OOS_END and date_index[d] + 1 < n_d
    ]

    cash = INIT_CASH
    shares = np.zeros(n_c, dtype=float)
    pending_sell = set()  # 未成交的清仓指令
    last_score = {}

    nav_rows = []
    pos_rows = []
    trade_rows = []
    ic_rows = []
    skip_rows = []
    filter_rows = []
    ca_skip = 0
    name_missing = 0

    def mark_equity(di: int, use_open: bool) -> float:
        """按开盘或收盘未复权价估值；停牌用最近有效收盘。"""
        eq = cash
        px = open_ if use_open else close
        for ci in np.where(shares > 0)[0]:
            p = px[di, ci]
            if not finite_pos(p) or (not use_open and int(suspend[di, ci]) == 1):
                p = last_close[di, ci]
            if not finite_pos(p) and use_open:
                p = last_close[di - 1, ci] if di > 0 else np.nan
            if finite_pos(p):
                eq += shares[ci] * p
        return float(eq)

    def apply_ca(di: int) -> None:
        """除权除息日开盘前，按后复权因子比例调整持股，现金不变。"""
        nonlocal ca_skip
        if di <= 0:
            return
        for ci in np.where(shares > 0)[0]:
            f1 = factor[di, ci]
            f0 = factor[di - 1, ci]
            if not (finite_pos(f1) and finite_pos(f0)):
                ca_skip += 1
                continue
            ratio = f1 / f0
            if not finite_pos(ratio):
                ca_skip += 1
                continue
            shares[ci] = shares[ci] * ratio

    def can_sell(di: int, ci: int) -> bool:
        """开盘可卖：未停牌、有开盘价、开盘价高于跌停价。"""
        if int(suspend[di, ci]) == 1:
            return False
        p = open_[di, ci]
        ld = limit_down[di, ci]
        if not finite_pos(p):
            return False
        if finite_pos(ld) and p <= ld:
            return False
        return True

    def can_buy(di: int, ci: int) -> bool:
        """开盘可买：未停牌、有开盘价、开盘价低于涨停价。"""
        if int(suspend[di, ci]) == 1:
            return False
        p = open_[di, ci]
        lu = limit_up[di, ci]
        if not finite_pos(p):
            return False
        if finite_pos(lu) and p >= lu:
            return False
        return True

    def execute_sell(di: int, ci: int, qty: float, reason: str) -> bool:
        """卖出指定股数；清仓可含零股。"""
        nonlocal cash
        if qty <= 0 or shares[ci] <= 0:
            return False
        qty = min(qty, shares[ci])
        if not can_sell(di, ci):
            return False
        px = float(open_[di, ci])
        notional = qty * px
        comm, stamp = sell_fee(notional, dates[di])
        cash += notional - comm - stamp
        shares[ci] -= qty
        if shares[ci] <= 1e-10:
            shares[ci] = 0.0
            pending_sell.discard(ci)
        trade_rows.append(
            {
                "date": dates[di],
                "code": codes[ci],
                "side": "SELL",
                "price": px,
                "shares": qty,
                "amount": notional,
                "commission": comm,
                "stamp_tax": stamp,
                "reason": reason,
            }
        )
        return True

    def execute_buy(di: int, ci: int, qty: int, reason: str) -> bool:
        """按整手买入；现金不足则失败。"""
        nonlocal cash
        if qty < LOT or not can_buy(di, ci):
            return False
        px = float(open_[di, ci])
        notional = qty * px
        fee = buy_fee(notional)
        if cash + 1e-8 < notional + fee:
            return False
        cash -= notional + fee
        shares[ci] += qty
        trade_rows.append(
            {
                "date": dates[di],
                "code": codes[ci],
                "side": "BUY",
                "price": px,
                "shares": qty,
                "amount": notional,
                "commission": fee,
                "stamp_tax": 0.0,
                "reason": reason,
            }
        )
        return True

    def try_pending_sells(di: int) -> None:
        """顺延卖出：每个交易日开盘继续尝试，直到成交。"""
        for ci in list(pending_sell):
            if shares[ci] <= 0:
                pending_sell.discard(ci)
                continue
            execute_sell(di, ci, shares[ci], "delayed_exit")

    def score_on_signal(di: int) -> tuple[list[tuple[float, str, int]], dict]:
        """在调仓日计算过滤后 SCORE，返回降序名单和剔除计数。"""
        nonlocal name_missing
        stats = {
            "date": dates[di],
            "csi800": 0,
            "suspend_or_volume": 0,
            "st_or_delist_name": 0,
            "name_missing": 0,
            "listing_lt_120": 0,
            "ipo_missing": 0,
            "amount20_lt_50m": 0,
            "window25_invalid": 0,
            "ret5_invalid": 0,
            "turn_invalid": 0,
            "eligible": 0,
        }
        cands = []
        d = dates[di]
        for ci, code in enumerate(codes):
            if not member[di, ci]:
                continue
            stats["csi800"] += 1
            if int(suspend[di, ci]) != 0 or not (np.isfinite(volume[di, ci]) and volume[di, ci] > 0):
                stats["suspend_or_volume"] += 1
                continue
            name = pit_names.get((code, d), "")
            if not name:
                stats["name_missing"] += 1
                name_missing += 1
            elif ("ST" in name) or ("退" in name):
                stats["st_or_delist_name"] += 1
                continue
            ipo = ipo_map.get(code)
            if not ipo:
                stats["ipo_missing"] += 1
                continue
            # 上市次一交易日起算，含 T，停牌日计入。
            ipo_i = None
            for k, dd in enumerate(dates):
                if dd >= ipo:
                    ipo_i = k
                    break
            if ipo_i is None:
                stats["ipo_missing"] += 1
                continue
            start_i = ipo_i + 1
            listed_days = di - start_i + 1
            if listed_days < LISTING_MIN:
                stats["listing_lt_120"] += 1
                continue
            if di < 24:
                stats["window25_invalid"] += 1
                continue
            amt_win = amount[di - 19 : di + 1, ci]
            if amt_win.size < 20 or (not np.all(np.isfinite(amt_win))) or float(np.mean(amt_win)) < AMOUNT_MIN:
                stats["amount20_lt_50m"] += 1
                continue
            ok_win = True
            for k in range(di - 24, di + 1):
                if not (
                    finite_pos(close[k, ci])
                    and finite_pos(turnover[k, ci])
                    and int(suspend[k, ci]) == 0
                    and finite_pos(factor[k, ci])
                ):
                    ok_win = False
                    break
            if not ok_win:
                stats["window25_invalid"] += 1
                continue
            c0 = close[di, ci] * factor[di, ci]
            c5 = close[di - 5, ci] * factor[di - 5, ci]
            if not (finite_pos(c0) and finite_pos(c5)):
                stats["ret5_invalid"] += 1
                continue
            ret5 = c0 / c5 - 1.0
            turn5 = float(np.mean(turnover[di - 4 : di + 1, ci]))
            turn20 = float(np.mean(turnover[di - 24 : di - 4, ci]))
            if not (np.isfinite(turn5) and np.isfinite(turn20) and turn20 > 0):
                stats["turn_invalid"] += 1
                continue
            turn_ratio = turn5 / turn20 - 1.0
            cands.append((ci, code, ret5, turn_ratio))

        if len(cands) < 2:
            stats["eligible"] = len(cands)
            return [], stats
        ret = np.array([x[2] for x in cands], dtype=float)
        tr = np.array([x[3] for x in cands], dtype=float)
        ret_std = float(np.std(ret, ddof=1))
        tr_std = float(np.std(tr, ddof=1))
        z_ret = np.zeros_like(ret) if ret_std <= Z_EPS else (ret - ret.mean()) / ret_std
        z_tr = np.zeros_like(tr) if tr_std <= Z_EPS else (tr - tr.mean()) / tr_std
        scored = []
        for i, (ci, code, ret5, turn_ratio) in enumerate(cands):
            score = -0.7 * float(z_ret[i]) - 0.3 * float(z_tr[i])
            scored.append((score, code, ci, ret5, turn_ratio))
        scored.sort(key=lambda x: (-x[0], x[1]))
        stats["eligible"] = len(scored)
        return scored, stats

    def fwd_ret(ci: int, di: int) -> float:
        """IC 用前瞻收益：T+1 开盘到 T+5 收盘，后复权。"""
        if di + 5 >= n_d:
            return float("nan")
        o1 = open_[di + 1, ci]
        f1 = factor[di + 1, ci]
        c5 = close[di + 5, ci]
        f5 = factor[di + 5, ci]
        if int(suspend[di + 1, ci]) == 1 or int(suspend[di + 5, ci]) == 1:
            return float("nan")
        if not (finite_pos(o1) and finite_pos(f1) and finite_pos(c5) and finite_pos(f5)):
            return float("nan")
        return float((c5 * f5) / (o1 * f1) - 1.0)

    # 预计算每个交易日的基准成分收益。
    bench_ret = np.zeros(n_d, dtype=float)
    for di in range(1, n_d):
        rets = []
        for ci in np.where(member[di])[0]:
            # 停牌或无有效收盘：当日收益记 0。
            if int(suspend[di, ci]) == 1 or not finite_pos(close[di, ci]) or not finite_pos(factor[di, ci]):
                rets.append(0.0)
                continue
            adj_t = close[di, ci] * factor[di, ci]
            # 前一日停牌则用最近有效复权收盘。
            if int(suspend[di - 1, ci]) == 1 or not finite_pos(close[di - 1, ci]) or not finite_pos(factor[di - 1, ci]):
                prev = last_adj[di - 1, ci]
            else:
                prev = close[di - 1, ci] * factor[di - 1, ci]
            if not finite_pos(prev):
                rets.append(0.0)
            else:
                rets.append(adj_t / prev - 1.0)
        bench_ret[di] = float(np.mean(rets)) if rets else 0.0

    pending_signal = None  # (signal_di, top_list)
    last_target_codes: list[str] = []

    for di, d in enumerate(dates):
        if d < WARMUP_START:
            continue
        # 开盘：公司行动、顺延卖出、若昨日是信号日则调仓。
        if d >= IS_START:
            apply_ca(di)
            try_pending_sells(di)
            if pending_signal is not None:
                sig_di, scored = pending_signal
                pending_signal = None
                top = scored[:TOPK]
                top_cis = [x[2] for x in top]
                top_set = set(top_cis)
                last_score = {x[2]: x[0] for x in scored}
                # 先清仓不在新 Top20 的旧持仓。
                for ci in np.where(shares > 0)[0]:
                    if ci in top_set:
                        pending_sell.discard(ci)
                        continue
                    pending_sell.add(ci)
                    execute_sell(di, ci, shares[ci], "rebalance_exit")
                # 目标权益：清仓后、超配减持前，按开盘估值。
                equity_base = mark_equity(di, use_open=True)
                target_shares = {}
                for score, code, ci, *_ in top:
                    px = open_[di, ci]
                    if not finite_pos(px):
                        target_shares[ci] = 0
                        continue
                    raw = math.floor((equity_base * TARGET_WEIGHT) / px / LOT) * LOT
                    target_shares[ci] = int(raw)
                sold_today = set()
                # 超配减持。
                for ci in top_cis:
                    cur = shares[ci]
                    tgt = target_shares.get(ci, 0)
                    if cur > tgt:
                        delta = math.floor((cur - tgt) / LOT) * LOT
                        if delta >= LOT:
                            ok = execute_sell(di, ci, float(delta), "rebalance_trim")
                            if ok:
                                sold_today.add(ci)
                # 买入/补仓按 SCORE 降序。
                buy_queue = []
                for score, code, ci, *_ in scored:
                    if ci not in top_set:
                        continue
                    if ci in sold_today:
                        continue
                    tgt = target_shares.get(ci, 0)
                    if shares[ci] + 1e-8 < tgt:
                        buy_queue.append((score, code, ci, tgt))
                buy_queue.sort(key=lambda x: (-x[0], x[1]))
                for score, code, ci, tgt in buy_queue:
                    need = tgt - shares[ci]
                    qty = int(math.floor(need / LOT) * LOT)
                    if qty < LOT:
                        continue
                    px = open_[di, ci]
                    if not finite_pos(px):
                        continue
                    # 现金不够买满则按可买整手下修。
                    max_qty = int(math.floor(cash / (px * (1.0 + BUY_COMM)) / LOT) * LOT)
                    # 最低佣金可能导致再少一手。
                    while max_qty >= LOT:
                        notional = max_qty * px
                        if cash + 1e-8 >= notional + buy_fee(notional):
                            break
                        max_qty -= LOT
                    qty = min(qty, max_qty)
                    if qty < LOT:
                        continue
                    execute_buy(di, ci, qty, "rebalance_buy")
                last_target_codes = [codes[ci] for ci in top_cis]

        # 收盘记账。
        equity = mark_equity(di, use_open=False) if d >= IS_START else INIT_CASH
        nav_rows.append(
            {
                "date": d,
                "nav": equity / INIT_CASH,
                "cash": cash if d >= IS_START else INIT_CASH,
                "holdings_value": (equity - cash) if d >= IS_START else 0.0,
                "equity": equity,
            }
        )
        if d >= IS_START:
            for ci in np.where(shares > 0)[0]:
                px = close[di, ci]
                if not finite_pos(px) or int(suspend[di, ci]) == 1:
                    px = last_close[di, ci]
                px = float(px) if finite_pos(px) else float("nan")
                w = (shares[ci] * px / equity) if (finite_pos(px) and equity > 0) else float("nan")
                pos_rows.append(
                    {
                        "date": d,
                        "code": codes[ci],
                        "shares": shares[ci],
                        "close": px,
                        "weight": w,
                    }
                )

        # 收盘后若是信号日，生成次日开盘指令，并计算 IC。
        if d in signal_dates:
            scored, stats = score_on_signal(di)
            filter_rows.append(stats)
            if len(scored) < 2:
                skip_rows.append({"date": d, "reason": "eligible_lt_2", "eligible": len(scored)})
            else:
                pending_signal = (di, scored)
                pairs_s = []
                pairs_r = []
                for score, code, ci, *_ in scored:
                    fr = fwd_ret(ci, di)
                    if np.isfinite(fr):
                        pairs_s.append(score)
                        pairs_r.append(fr)
                ic = float("nan")
                if len(pairs_s) >= IC_MIN_N:
                    ic = float(pd.Series(pairs_s).corr(pd.Series(pairs_r), method="spearman"))
                ic_rows.append(
                    {
                        "date": d,
                        "spearman_ic": ic,
                        "n_ic": len(pairs_s),
                        "n_eligible": len(scored),
                    }
                )

    nav_df = pd.DataFrame(nav_rows)
    # 基准净值：样本内外分别归一。
    nav_df["benchmark_ret"] = nav_df["date"].map(lambda x: bench_ret[date_index[x]])
    is_mask = (nav_df["date"] >= IS_START) & (nav_df["date"] <= IS_END)
    oos_mask = (nav_df["date"] >= OOS_START) & (nav_df["date"] <= OOS_END)
    nav_df["benchmark_nav"] = np.nan
    for mask, start in ((is_mask, IS_START), (oos_mask, OOS_START)):
        idx = nav_df.index[mask]
        bnav = 1.0
        for i, ix in enumerate(idx):
            if nav_df.at[ix, "date"] == start:
                bnav = 1.0
            else:
                bnav *= 1.0 + float(nav_df.at[ix, "benchmark_ret"])
            nav_df.at[ix, "benchmark_nav"] = bnav

    def segment_metrics(start: str, end: str) -> dict:
        """按冻结口径计算一段样本的收益、超额、夏普、回撤和 IC。"""
        sub = nav_df[(nav_df["date"] >= start) & (nav_df["date"] <= end)].copy()
        if sub.empty:
            return {}
        # 区间首日净值归一到 1。
        nav0 = float(sub.iloc[0]["nav"])
        sub["nav_n"] = sub["nav"] / nav0
        rets = sub["nav_n"].pct_change().to_numpy()
        rets[0] = 0.0
        bnav = sub["benchmark_nav"].to_numpy()
        brets = np.zeros_like(bnav)
        brets[1:] = bnav[1:] / bnav[:-1] - 1.0
        excess = rets - brets
        n_days = max(len(sub) - 1, 1)
        ic_sub = [r for r in ic_rows if start <= r["date"] <= end and np.isfinite(r["spearman_ic"])]
        ic_vals = np.array([r["spearman_ic"] for r in ic_sub], dtype=float)
        ic_mean = float(np.mean(ic_vals)) if ic_vals.size else float("nan")
        ic_std = float(np.std(ic_vals, ddof=1)) if ic_vals.size >= 2 else float("nan")
        icir = float(ic_mean / ic_std) if ic_vals.size >= 2 and ic_std > 0 else float("nan")
        # 换手：区间内成交金额 / 平均权益。
        trades = [t for t in trade_rows if start <= t["date"] <= end]
        traded = float(sum(t["amount"] for t in trades))
        avg_eq = float(sub["equity"].mean())
        turnover = traded / avg_eq if avg_eq > 0 else float("nan")
        return {
            "start": start,
            "end": end,
            "n_days": int(len(sub)),
            "nav_start": float(sub.iloc[0]["nav_n"]),
            "nav_end": float(sub.iloc[-1]["nav_n"]),
            "benchmark_end": float(sub.iloc[-1]["benchmark_nav"]),
            "annual_return": annualize(float(sub.iloc[-1]["nav_n"]), 1.0, n_days),
            "benchmark_annual_return": annualize(float(sub.iloc[-1]["benchmark_nav"]), 1.0, n_days),
            "annual_excess": annualize(float(sub.iloc[-1]["nav_n"]), 1.0, n_days)
            - annualize(float(sub.iloc[-1]["benchmark_nav"]), 1.0, n_days),
            "sharpe": sharpe_ratio(rets[1:]),
            "info_ratio": info_ratio(excess[1:]),
            "max_drawdown": max_drawdown(sub["nav_n"].to_numpy()),
            "ic_mean": ic_mean,
            "icir": icir,
            "ic_n": int(ic_vals.size),
            "turnover": turnover,
            "n_trades": len(trades),
        }

    is_metrics = segment_metrics(IS_START, IS_END)
    oos_metrics = segment_metrics(OOS_START, OOS_END)

    gates = {
        "annual_return_gt_0": bool(oos_metrics.get("annual_return", float("nan")) > 0),
        "annual_excess_gt_2pct": bool(oos_metrics.get("annual_excess", float("nan")) > 0.02),
        "sharpe_gt_0_5": bool(oos_metrics.get("sharpe", float("nan")) > 0.5),
        "info_ratio_gt_0_3": bool(oos_metrics.get("info_ratio", float("nan")) > 0.3),
        "max_drawdown_le_30pct": bool(oos_metrics.get("max_drawdown", float("nan")) <= 0.30),
        "ic_mean_gt_0_01": bool(oos_metrics.get("ic_mean", float("nan")) > 0.01),
        "icir_gt_0_2": bool(oos_metrics.get("icir", float("nan")) > 0.2),
    }
    verdict = "PASS" if all(gates.values()) else "FAIL"

    # 样本内外分别输出净值：DeepSeek 要求每日净值含 benchmark_nav。
    out_nav = nav_df[(nav_df["date"] >= IS_START) & (nav_df["date"] <= OOS_END)][
        ["date", "nav", "cash", "holdings_value", "benchmark_nav"]
    ].copy()
    # 为便于阅读，同时给出分段归一净值。
    out_nav.to_csv(OUT_DIR / "nav_daily.csv", index=False)
    pd.DataFrame(pos_rows).to_csv(OUT_DIR / "positions_daily.csv", index=False)
    pd.DataFrame(trade_rows).to_csv(OUT_DIR / "trades.csv", index=False)
    pd.DataFrame(ic_rows).to_csv(OUT_DIR / "ic_by_signal.csv", index=False)
    pd.DataFrame(filter_rows).to_csv(OUT_DIR / "filter_counts.csv", index=False)
    pd.DataFrame(skip_rows).to_csv(OUT_DIR / "skip_log.csv", index=False)

    fwd_after = snapshot_forward()
    fwd_before = json.loads(FORWARD_BEFORE.read_text()) if FORWARD_BEFORE.exists() else {}
    forward_unchanged = fwd_before.get("root_sha256") == fwd_after.get("root_sha256")

    gate = {
        "package": "DeepSeek_CSI800_REV5_TURN_WEEKLY_v1",
        "spec_id": "FZ-2026-12-20-V1",
        "paper": "NO",
        "live": "NO",
        "forward_unchanged": bool(forward_unchanged),
        "verdict": verdict,
        "tradable": verdict == "PASS",
        "gates": gates,
        "is": is_metrics,
        "oos": oos_metrics,
        "ca_skip": ca_skip,
        "name_missing_events": name_missing,
        "n_signal_dates": len(signal_dates),
        "n_skips": len(skip_rows),
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "forward_check.json").write_text(
        json.dumps(
            {
                "before": fwd_before.get("root_sha256"),
                "after": fwd_after.get("root_sha256"),
                "unchanged": forward_unchanged,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (OUT_DIR / "metrics.json").write_text(
        json.dumps({"is": is_metrics, "oos": oos_metrics}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    report = f"""# CSI800 周频短期反转—换手回落只做多

Paper=NO，Live=NO。本报告只记录历史研究回测，不构成实盘许可。

## 冻结规格

- 规格编号：FZ-2026-12-20-V1
- 宇宙：CSI800 PIT
- 信号：SCORE = -0.7*z(RET5) - 0.3*z(TURN_RATIO)
- 回看：T-24 至 T；预测窗口仅用于 IC：T+1 开盘至 T+5 收盘
- 组合：Top20，每只目标 5%，不足 20 只不把剩余资金摊完
- 调仓：每周最后一个交易日收盘出信号，下一交易日开盘成交
- 成本：佣金买卖各 5bp，最低 5 元；卖出印花税 2023-08-28 前 1‰、之后 0.5‰；滑点 0
- 样本内：2010-01-04 ~ 2019-12-31
- 样本外：2020-01-02 ~ 2026-11-12
- 基准：CSI800 PIT 日频等权，收盘到收盘

## 样本内

- 年化净收益：{is_metrics.get("annual_return")}
- 基准年化：{is_metrics.get("benchmark_annual_return")}
- 年化净超额：{is_metrics.get("annual_excess")}
- 夏普：{is_metrics.get("sharpe")}
- 信息比率：{is_metrics.get("info_ratio")}
- 最大回撤：{is_metrics.get("max_drawdown")}
- IC 均值：{is_metrics.get("ic_mean")}
- ICIR：{is_metrics.get("icir")}
- 换手：{is_metrics.get("turnover")}

## 样本外

- 年化净收益：{oos_metrics.get("annual_return")}
- 基准年化：{oos_metrics.get("benchmark_annual_return")}
- 年化净超额：{oos_metrics.get("annual_excess")}
- 夏普：{oos_metrics.get("sharpe")}
- 信息比率：{oos_metrics.get("info_ratio")}
- 最大回撤：{oos_metrics.get("max_drawdown")}
- IC 均值：{oos_metrics.get("ic_mean")}
- ICIR：{oos_metrics.get("icir")}
- 换手：{oos_metrics.get("turnover")}

## 样本外门槛

{json.dumps(gates, ensure_ascii=False, indent=2)}

## 最终判定

{verdict}

Forward 未改：{forward_unchanged}
"""
    (OUT_DIR / "REPORT.md").write_text(report, encoding="utf-8")
    print(json.dumps(gate, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
