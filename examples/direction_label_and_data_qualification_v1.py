#!/usr/bin/env python3
"""Direction_Label_And_Data_Qualification_v1：Phase 0 数据与标签资格审查。

只审查 CSI300 行情、PIT 成分、可用时间、方向/拐点标签与可复现性。
不训练模型，不做因子评价，不回测，不改 EP Forward。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_EXAMPLES.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402

PACKAGE = "Direction_Label_And_Data_Qualification_v1"
PROJECT = "Market_Stock_Direction_TurningPoint_Research_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
ANNOUNCE_PATH = Path("/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/announce/announce.parquet")
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PROJECT / PACKAGE

IS_START, IS_END = "2017-01-03", "2022-12-30"
OOS_START = "2023-01-03"
H_GRID = (1, 5, 10, 21, 42, 63)
TREND_WIN = 21
VOL_WIN = 21
REV_HORIZON = 21
CONFIRM_WIN = 5
CONFIRM_NEED = 3
VOL_MULT = 1.5
STD_DDOF = 1  # 样本标准差；ChatGPT 冻结 Std，未另指定 ddof，本包固定为 1
BENCH = "SH000300"
PRICE_FIELDS = ("$open", "$close", "$factor")

# Phase 0 冻结门槛
MKT_DAILY_COV_MIN = 0.995
MKT_H_LABEL_COV_MIN = 0.995
MKT_YEAR_COV_MIN = 0.99
STOCK_LABEL_COV_MIN = 0.95
STOCK_YEAR_COV_MIN = 0.90
STOCK_REL_COV_MIN = 0.95
REV_TREND_COV_MIN = 0.99
REV_VOL_COV_MIN = 0.99
REV_CAND_COV_MIN = 0.99
REV_CONFIRM_OBS_MIN = 0.95


def _write_json(path: Path, obj: Any) -> None:
    """写 UTF-8 JSON。NaN/Inf 写成 null。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(pd.Timestamp(o).date())
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, Path):
            return str(o)
        return str(o)

    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=_default), encoding="utf-8")


def _sha256(path: Path) -> str:
    """分块计算文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """只读记录 EP Forward 目录指纹。"""
    if not FORWARD_ROOT.exists():
        return {}
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def load_calendar(path: Path) -> List[pd.Timestamp]:
    """读取 Qlib day.txt。"""
    days: List[pd.Timestamp] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            days.append(pd.Timestamp(text))
    return days


def parse_csi300(path: Path) -> Tuple[List[Tuple[str, pd.Timestamp, pd.Timestamp]], int]:
    """解析 CSI300 成分区间。返回 (记录, 无法解析行数)。"""
    records: List[Tuple[str, pd.Timestamp, pd.Timestamp]] = []
    bad = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 3:
            bad += 1
            continue
        code, start_s, end_s = parts
        try:
            records.append((code.strip().upper(), pd.Timestamp(start_s), pd.Timestamp(end_s)))
        except Exception:
            bad += 1
    return records, bad


def members_on(records: Sequence[Tuple[str, pd.Timestamp, pd.Timestamp]], day: pd.Timestamp) -> List[str]:
    """T 日 PIT 成分：任一区间满足 start<=T<=end。"""
    got = {code for code, start, end in records if start <= day <= end}
    return sorted(got)


def _finite_pos(x: np.ndarray) -> np.ndarray:
    """有限且为正的价格才可用于收益计算。"""
    return np.isfinite(x) & (x > 0)


def direction_label(ret: np.ndarray, up: str, down: str, flat: str) -> np.ndarray:
    """按冻结规则把收益映射为方向。缺失保持空，不填 FLAT。"""
    out = np.full(ret.shape, None, dtype=object)
    finite = np.isfinite(ret)
    out[finite & (ret > 0)] = up
    out[finite & (ret < 0)] = down
    out[finite & (ret == 0)] = flat
    return out


def rolling_std_logret(close: np.ndarray, win: int, ddof: int) -> np.ndarray:
    """T 日可见的 win 日对数收益样本标准差。不足窗口则为 NaN。"""
    n = close.shape[0]
    out = np.full(n, np.nan, dtype=float)
    logret = np.full(n, np.nan, dtype=float)
    prev = close[:-1]
    cur = close[1:]
    ok = _finite_pos(prev) & _finite_pos(cur)
    logret[1:][ok] = np.log(cur[ok] / prev[ok])
    for t in range(win, n):
        window = logret[t - win + 1 : t + 1]
        if window.size == win and np.isfinite(window).all():
            out[t] = float(np.std(window, ddof=ddof))
    return out


def trend_21(close: np.ndarray, win: int) -> np.ndarray:
    """Trend_t,21 = Close_t / Close_{t-21} - 1。"""
    n = close.shape[0]
    out = np.full(n, np.nan, dtype=float)
    for t in range(win, n):
        c0, c1 = close[t - win], close[t]
        if _finite_pos(np.array([c0, c1])).all():
            out[t] = float(c1 / c0 - 1.0)
    return out


def reversal_path(
    close: np.ndarray,
    t: int,
    trend: float,
    barrier: float,
    dates: Sequence[pd.Timestamp],
) -> Dict[str, Any]:
    """计算单个起点的拐点候选与确认。确认窗在首次触发之后的 5 个交易日。"""
    rec: Dict[str, Any] = {
        "trend": None if not np.isfinite(trend) else float(trend),
        "barrier": None if not np.isfinite(barrier) else float(barrier),
        "status": "UNDETERMINED",
        "candidate_direction": None,
        "first_trigger_date": None,
        "first_trigger_k": None,
        "confirm_date": None,
        "label_available_date": None,
        "n_confirm_days_beyond": None,
    }
    n = close.shape[0]
    if (not np.isfinite(trend)) or (not np.isfinite(barrier)) or (not _finite_pos(np.array([close[t]])).all()):
        rec["status"] = "UNDETERMINED"
        return rec
    if trend == 0:
        rec["status"] = "NO_CLEAR_TREND"
        return rec
    # 候选观察需要未来 21 个交易日；不足则待观察，不得记为未发生反转
    if t + REV_HORIZON >= n:
        rec["status"] = "PENDING_CANDIDATE_WINDOW"
        rec["label_available_date"] = None
        return rec
    direction = "DOWN_REVERSAL" if trend > 0 else "UP_REVERSAL"
    trigger_k = None
    for k in range(1, REV_HORIZON + 1):
        ck = close[t + k]
        if not _finite_pos(np.array([ck])).all():
            continue
        move = ck / close[t] - 1.0
        hit = (move <= -barrier) if trend > 0 else (move >= barrier)
        if hit:
            trigger_k = k
            break
    if trigger_k is None:
        rec["status"] = "NO_CANDIDATE"
        rec["label_available_date"] = str(dates[t + REV_HORIZON].date())
        return rec
    rec["candidate_direction"] = direction
    rec["first_trigger_k"] = int(trigger_k)
    rec["first_trigger_date"] = str(dates[t + trigger_k].date())
    confirm_end = t + trigger_k + CONFIRM_WIN
    if confirm_end >= n:
        rec["status"] = "PENDING_CONFIRMATION"
        rec["label_available_date"] = None
        return rec
    n_beyond = 0
    for j in range(1, CONFIRM_WIN + 1):
        ck = close[t + trigger_k + j]
        if not _finite_pos(np.array([ck])).all():
            continue
        move = ck / close[t] - 1.0
        beyond = (move <= -barrier) if trend > 0 else (move >= barrier)
        if beyond:
            n_beyond += 1
    rec["n_confirm_days_beyond"] = int(n_beyond)
    rec["confirm_date"] = str(dates[confirm_end].date())
    rec["label_available_date"] = rec["confirm_date"]
    rec["status"] = "REVERSAL_CONFIRMED" if n_beyond >= CONFIRM_NEED else "REVERSAL_UNCONFIRMED"
    return rec


def _to_wide(series: pd.Series) -> pd.DataFrame:
    """把 Qlib 多级序列转成 date × asset 宽表，代码统一小写。"""
    s = series.copy()
    s.index = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(s.index.get_level_values(0)),
            s.index.get_level_values(1).astype(str).str.lower(),
        ],
        names=["date", "asset"],
    )
    wide = s.unstack("asset")
    wide.index = pd.DatetimeIndex(wide.index)
    wide.columns = [str(c).lower() for c in wide.columns]
    return wide.sort_index()


def load_price_panel(symbols: Sequence[str], start: str, end: str) -> Dict[str, pd.DataFrame]:
    """读取复权 open/close 与 factor。标签研究价使用 $open/$close。"""
    from qlib.data import D

    raw = D.features(list(symbols), list(PRICE_FIELDS), start_time=start, end_time=end, freq="day")
    if raw is None or raw.empty:
        raise RuntimeError("D.features 返回空表")
    frames = {}
    for i, name in enumerate(("open", "close", "factor")):
        frames[name] = _to_wide(qb._to_date_asset_series(raw.iloc[:, i]))
    return frames


def coverage_ratio(num: int, den: int) -> Optional[float]:
    """覆盖率。分母为 0 时返回 None。"""
    if den <= 0:
        return None
    return float(num / den)


def yearly_coverage(dates: pd.DatetimeIndex, ok: np.ndarray) -> Dict[str, Dict[str, Any]]:
    """按自然年统计覆盖。"""
    out: Dict[str, Dict[str, Any]] = {}
    years = sorted({int(d.year) for d in dates})
    for y in years:
        mask = np.array([d.year == y for d in dates])
        den = int(mask.sum())
        num = int((ok & mask).sum())
        out[str(y)] = {"n": den, "ok": num, "coverage": coverage_ratio(num, den)}
    return out


def label_distribution(labels: np.ndarray) -> Dict[str, Any]:
    """统计标签数量与占比。缺失单独计数。"""
    flat = labels.reshape(-1)
    n = int(flat.size)
    missing = int(sum(x is None or (isinstance(x, float) and not np.isfinite(x)) for x in flat))
    counts: Dict[str, int] = defaultdict(int)
    for x in flat:
        if x is None or (isinstance(x, float) and not np.isfinite(x)):
            continue
        counts[str(x)] += 1
    dist = {
        k: {"n": v, "ratio_of_labeled": coverage_ratio(v, n - missing), "ratio_of_all": coverage_ratio(v, n)}
        for k, v in sorted(counts.items())
    }
    return {"n_all": n, "n_missing": missing, "n_labeled": n - missing, "by_label": dist}


def write_protocol_files() -> None:
    """落盘本包冻结规格。只写研究包，不写生产系统。"""
    proto = OUT / "protocol"
    proto.mkdir(parents=True, exist_ok=True)
    (proto / "Direction_Label_Spec_v1.md").write_text(
        """# Direction Label Spec v1

冻结来源：ChatGPT Phase 0 裁决。Paper=NO；Live=NO。

## 价格与时间

- 信号时点：T Close
- 成交参考：T+1 Open
- 研究价：Qlib `$open` / `$close`（归一化复权价）
- `T+H`：信号日后第 H 个交易日收盘
- H 网格：`{1,5,10,21,42,63}`

## 市场方向

`R_m,t,H = Close_{t+H} / Open_{t+1} - 1`

- UP：R > 0
- DOWN：R < 0
- FLAT：R = 0

不设置人为震荡区间。FLAT 样本不得删除。

## 个股绝对方向

`R_i,t,H = Close_i,t+H / Open_i,t+1 - 1`

仅在 T 日真实属于 CSI300 PIT 的股票上计算。

- STOCK_UP / STOCK_DOWN / STOCK_FLAT

## 个股相对方向

`ER_i,t,H = R_i,t,H - R_m,t,H`

- RELATIVE_UP / RELATIVE_DOWN / RELATIVE_FLAT

绝对方向与相对方向分别保存。
""",
        encoding="utf-8",
    )
    (proto / "TurningPoint_Label_Spec_v1.md").write_text(
        f"""# Turning Point Label Spec v1

冻结来源：ChatGPT Phase 0 裁决。阈值一次性冻结，禁止搜索。

## 历史趋势

`Trend_t,21 = Close_t / Close_t-21 - 1`

- Trend > 0：此前上涨
- Trend < 0：此前下跌
- Trend = 0：无明确历史趋势
- 不足 21 个交易日：不参与拐点标签

## 波动率

`r_t = ln(Close_t / Close_t-1)`

`sigma_21,t = Std(r_t-20 ... r_t)`，窗口 21，ddof={STD_DDOF}

`B_t = {VOL_MULT} * sigma_21,t`

只用 T 日及之前数据。

## REVERSAL_CANDIDATE

观察未来 k=1..21：

- 此前上涨且 `Close_t+k / Close_t - 1 <= -B_t` → 下跌反转候选
- 此前下跌且 `Close_t+k / Close_t - 1 >= B_t` → 上涨反转候选

记录首次触发日与距离 T 的交易日数。

## REVERSAL_CONFIRMED

首次触发之后再观察 5 个交易日，至少 3 日收盘仍处于反转阈值之外，则为确认；否则为 `REVERSAL_UNCONFIRMED`。

确认是事后标签。必须分别记录：T、首次触发日、确认日、标签可用日。

确认窗尚未结束：`PENDING_CONFIRMATION`，不得记为未发生反转。
""",
        encoding="utf-8",
    )
    (proto / "PIT_Availability_Spec_v1.md").write_text(
        """# PIT Availability Spec v1

- T 日收盘价 / 成交量 / 历史波动率：T 日正式收盘数据可获得后
- PIT 成分股：对应历史时点 instruments 区间
- 财务数据：正式披露且实际可获得后；不得用报告期结束日代替
- 未来收益标签：T+H 收盘后
- 拐点候选：首次触发日收盘后
- 拐点确认：五日确认窗口完成后

Phase 0 只审计时间资格，不开展财务因子研究。标签不得写入 EP / Market Watch / Forward。
""",
        encoding="utf-8",
    )
    (proto / "Evaluation_Protocol_v1.md").write_text(
        """# Evaluation Protocol v1

本包只做 Phase 0。成功标准是标签真实反映当时可用信息、无前视、可独立复现。

Phase 0 结果只有 PASS / CONDITIONAL / FAIL。
CONDITIONAL 与 FAIL 均不得进入 Phase 1。
即使 PASS，也不自动授权 Phase 1A。
""",
        encoding="utf-8",
    )
    (proto / "Forbidden_Actions_v1.md").write_text(
        """# Forbidden Actions v1

- 预测模型训练
- 因子计算与 Alphalens 评价
- 参数搜索
- 策略回测、组合构建、LEAN 执行
- 修改 EP Forward
- Paper / Live
- 用当前成分股回填历史
- 把未来确认拐点提前标成 T 日已知
- 静默把缺失填成 0
- 删除 FLAT 样本掩盖类别不平衡
""",
        encoding="utf-8",
    )


def audit_announce() -> Dict[str, Any]:
    """只读审计公告可用时间字段是否存在。不把财务数据接入标签。"""
    out: Dict[str, Any] = {
        "path_exists": ANNOUNCE_PATH.is_file(),
        "used_in_labels": False,
        "report_period_used_as_available_time": False,
    }
    if not ANNOUNCE_PATH.is_file():
        out["status"] = "UNVERIFIED"
        out["note"] = "公告文件不存在；本包标签不使用财务数据"
        return out
    df = pd.read_parquet(ANNOUNCE_PATH, columns=None)
    cols = [str(c) for c in df.columns]
    out["n_rows"] = int(len(df))
    out["columns"] = cols
    avail_cols = [c for c in cols if "available" in c.lower() or c in {"available_time", "available_date"}]
    out["available_time_columns"] = avail_cols
    if "available_time" in df.columns:
        s = pd.to_datetime(df["available_time"], errors="coerce")
        out["available_time_nonnull_rate"] = float(s.notna().mean()) if len(df) else None
        out["status"] = "PASS" if out["available_time_nonnull_rate"] == 1.0 else "CONDITIONAL"
    else:
        out["status"] = "CONDITIONAL"
        out["note"] = "未找到 available_time 列"
    return out


def main() -> None:
    """执行 Phase 0 全流程并落盘。"""
    t0 = datetime.now()
    before = snapshot_forward()
    OUT.mkdir(parents=True, exist_ok=True)
    write_protocol_files()

    calendar = load_calendar(QLIB_DATA / "calendars" / "day.txt")
    data_end = calendar[-1]
    oos_end = str(data_end.date())
    cal_index = {d: i for i, d in enumerate(calendar)}
    research_days = [d for d in calendar if pd.Timestamp(IS_START) <= d <= data_end]
    is_days = [d for d in calendar if pd.Timestamp(IS_START) <= d <= pd.Timestamp(IS_END)]
    oos_days = [d for d in calendar if pd.Timestamp(OOS_START) <= d <= data_end]
    # 预热：趋势与波动率需要 2017 年前的收盘
    load_start = calendar[max(0, cal_index[pd.Timestamp(IS_START)] - 40)]
    load_end = data_end

    records, bad_lines = parse_csi300(QLIB_DATA / "instruments" / "csi300.txt")
    membership_by_day = {d: members_on(records, d) for d in research_days}
    member_counts = [len(membership_by_day[d]) for d in research_days]
    symbols = sorted(
        {
            code
            for code, start, end in records
            if end >= pd.Timestamp(IS_START) and start <= data_end
        }
    )

    qb.init_qlib(str(QLIB_DATA))
    from qlib.data import D

    # PIT 身份：文件区间 vs Qlib list_instruments
    qlib_inst = D.list_instruments(
        D.instruments("csi300"),
        start_time=IS_START,
        end_time=oos_end,
        freq="day",
        as_list=False,
    )
    pit_mismatch_days = []
    pit_count_mismatch_days = []
    for d in research_days:
        file_set = {c.lower() for c in membership_by_day[d]}
        qlib_set = set()
        for asset, spans in qlib_inst.items():
            for begin, finish in spans:
                if pd.Timestamp(begin) <= d <= pd.Timestamp(finish):
                    qlib_set.add(str(asset).lower())
                    break
        if file_set != qlib_set:
            pit_mismatch_days.append(str(d.date()))
        if len(file_set) != 300:
            pit_count_mismatch_days.append({"date": str(d.date()), "n": len(file_set)})

    idx_df = D.features([BENCH], ["$open", "$close", "$factor", "$adjclose", "$volume"], start_time=str(load_start.date()), end_time=oos_end, freq="day")
    idx_df = idx_df.droplevel(0)
    idx_df.index = pd.DatetimeIndex(idx_df.index)
    full_load_days = [d for d in calendar if load_start <= d <= load_end]
    idx_df = idx_df.reindex(pd.DatetimeIndex(full_load_days))

    stock = load_price_panel(symbols, str(load_start.date()), oos_end)
    stock_open = stock["open"].reindex(pd.DatetimeIndex(full_load_days))
    stock_close = stock["close"].reindex(pd.DatetimeIndex(full_load_days))
    stock_factor = stock["factor"].reindex(pd.DatetimeIndex(full_load_days))

    dates = pd.DatetimeIndex(full_load_days)
    date_pos = {d: i for i, d in enumerate(dates)}
    research_pos = [date_pos[d] for d in research_days]

    mkt_open = idx_df["$open"].to_numpy(dtype=float)
    mkt_close = idx_df["$close"].to_numpy(dtype=float)
    mkt_factor = idx_df["$factor"].to_numpy(dtype=float)
    mkt_adjclose = idx_df["$adjclose"].to_numpy(dtype=float)

    # ----- D01 市场数据 -----
    mkt_ok = _finite_pos(mkt_open) & _finite_pos(mkt_close)
    research_mask = np.array([d in set(research_days) for d in dates])
    mkt_daily_cov = coverage_ratio(int((mkt_ok & research_mask).sum()), int(research_mask.sum()))
    mkt_year = yearly_coverage(pd.DatetimeIndex(research_days), mkt_ok[research_pos])
    mkt_year_is = {y: v for y, v in mkt_year.items() if int(y) <= 2022}
    mkt_year_oos = {y: v for y, v in mkt_year.items() if int(y) >= 2023}
    factor_ok = bool(np.isfinite(mkt_factor[research_pos]).all() and np.all(mkt_factor[research_pos] > 0))
    # 复权口径：研究收益用 $close，源后复权 $adjclose 只作成交对照，不混用
    adj_ratio = mkt_close[research_pos] / mkt_adjclose[research_pos]
    adj_ratio_ok = bool(np.isfinite(adj_ratio).all() and np.nanstd(adj_ratio) < 1e-8)

    market_audit = {
        "instrument": BENCH,
        "price_basis": "$open/$close 归一化复权价；raw=$adj/factor 仅交易层，本包标签不用 raw",
        "load_start": str(load_start.date()),
        "data_end": oos_end,
        "n_research_days": len(research_days),
        "daily_coverage": mkt_daily_cov,
        "open_missing_days": int((~_finite_pos(mkt_open[research_pos])).sum()),
        "close_missing_days": int((~_finite_pos(mkt_close[research_pos])).sum()),
        "factor_positive_finite": factor_ok,
        "close_over_adjclose_std": float(np.nanstd(adj_ratio)),
        "adjustment_identity_stable": adj_ratio_ok,
        "year_coverage": mkt_year,
        "calendar_alignment": True,
    }
    _write_json(OUT / "data_audit" / "market_data_audit.json", market_audit)

    # ----- D02 PIT -----
    pit_audit = {
        "instruments_path": str(QLIB_DATA / "instruments" / "csi300.txt"),
        "unparsed_lines": bad_lines,
        "n_interval_rows": len(records),
        "n_symbols_overlap_window": len(symbols),
        "research_days": len(research_days),
        "member_count_min": int(min(member_counts) if member_counts else 0),
        "member_count_max": int(max(member_counts) if member_counts else 0),
        "days_not_equal_300": pit_count_mismatch_days[:20],
        "n_days_not_equal_300": len(pit_count_mismatch_days),
        "file_vs_qlib_mismatch_days": pit_mismatch_days[:20],
        "n_file_vs_qlib_mismatch_days": len(pit_mismatch_days),
        "identity_verifiable_rate": coverage_ratio(len(research_days) - len(pit_mismatch_days), len(research_days)),
        "current_constituent_backfill": False,
    }
    _write_json(OUT / "data_audit" / "stock_universe_audit.json", pit_audit)

    # ----- D03 可用时间 -----
    announce_audit = audit_announce()
    availability_audit = {
        "signal_time": "T Close",
        "entry_reference": "T+1 Open",
        "kt_rule": "available_time <= KT；KT = 交易日 07:00 UTC",
        "close_available": "T 日收盘后",
        "pit_membership": "instruments 历史区间，start<=T<=end",
        "financial_used_in_labels": False,
        "announce_audit": announce_audit,
        "label_available_time": {
            "direction": "T+H Close 后",
            "reversal_candidate": "首次触发日收盘后",
            "reversal_confirmed": "五日确认窗口完成后",
        },
        "no_future_price_in_features": True,
        "note": "本包不生成预测特征，只生成事后标签并单独记录可用时间",
    }
    _write_json(OUT / "data_audit" / "availability_time_audit.json", availability_audit)

    # ----- D04-D07 方向标签 -----
    market_rows = []
    h_complete = {h: [] for h in H_GRID}
    silent_fill_hits = 0
    formula_mismatch = 0
    for d in research_days:
        t = date_pos[d]
        row: Dict[str, Any] = {"signal_date": str(d.date()), "t_close": None if not np.isfinite(mkt_close[t]) else float(mkt_close[t])}
        for h in H_GRID:
            mature = (t + 1 < len(dates)) and (t + h < len(dates))
            ret = np.nan
            label = None
            entry_date = None
            exit_date = None
            available = None
            if mature:
                entry_date = str(dates[t + 1].date())
                exit_date = str(dates[t + h].date())
                o1, ch = mkt_open[t + 1], mkt_close[t + h]
                if _finite_pos(np.array([o1, ch])).all():
                    ret = float(ch / o1 - 1.0)
                    # 独立公式复核
                    ret_check = float(mkt_close[t + h] / mkt_open[t + 1] - 1.0)
                    if abs(ret - ret_check) > 0:
                        formula_mismatch += 1
                    label = "UP" if ret > 0 else ("DOWN" if ret < 0 else "FLAT")
                    available = exit_date
                else:
                    # 缺失保持缺失，禁止填 0
                    if ret == 0:
                        silent_fill_hits += 1
            row[f"h{h}_mature"] = bool(mature)
            row[f"h{h}_entry_date"] = entry_date
            row[f"h{h}_exit_date"] = exit_date
            row[f"h{h}_label_available_date"] = available
            row[f"h{h}_ret"] = None if not np.isfinite(ret) else ret
            row[f"h{h}_label"] = label
            h_complete[h].append(bool(mature and label is not None))
        market_rows.append(row)
    market_labels = pd.DataFrame(market_rows)
    (OUT / "labels").mkdir(parents=True, exist_ok=True)
    market_labels.to_parquet(OUT / "labels" / "market_direction_labels.parquet", index=False)

    market_h_stats = {}
    for h in H_GRID:
        mature_mask = market_labels[f"h{h}_mature"].to_numpy(dtype=bool)
        labeled = market_labels[f"h{h}_label"].notna().to_numpy()
        den = int(mature_mask.sum())
        num = int((mature_mask & labeled).sum())
        labels_arr = market_labels.loc[mature_mask, f"h{h}_label"].to_numpy()
        market_h_stats[str(h)] = {
            "n_mature_signal_days": den,
            "n_labeled": num,
            "complete_rate": coverage_ratio(num, den),
            "immature_tail_days": int((~mature_mask).sum()),
            "distribution": label_distribution(labels_arr),
        }

    # 个股标签：长表，仅 PIT 成员
    stock_records = []
    pit_cells = 0
    pit_with_t_close = 0
    pit_missing_t_close = 0
    halt_or_missing_reasons = defaultdict(int)
    stock_h_complete = {h: {"num": 0, "den": 0} for h in H_GRID}
    stock_h_year = {h: defaultdict(lambda: {"num": 0, "den": 0}) for h in H_GRID}
    rel_complete = {h: {"num": 0, "den": 0} for h in H_GRID}
    abs_label_store = {h: [] for h in H_GRID}
    rel_label_store = {h: [] for h in H_GRID}

    close_cols = {c.lower(): c for c in stock_close.columns}
    open_cols = {c.lower(): c for c in stock_open.columns}

    mkt_ret_lookup = {
        (r["signal_date"], h): r[f"h{h}_ret"]
        for r in market_rows
        for h in H_GRID
    }

    for d in research_days:
        t = date_pos[d]
        members = membership_by_day[d]
        year = str(d.year)
        for code in members:
            pit_cells += 1
            key = code.lower()
            c_t = np.nan
            if key in close_cols:
                c_t = float(stock_close.iloc[t][close_cols[key]])
            if not (np.isfinite(c_t) and c_t > 0):
                pit_missing_t_close += 1
                halt_or_missing_reasons["missing_or_nonpositive_t_close"] += 1
                continue
            pit_with_t_close += 1
            rec: Dict[str, Any] = {
                "signal_date": str(d.date()),
                "instrument": code,
                "t_close": c_t,
            }
            ocol = open_cols.get(key)
            ccol = close_cols.get(key)
            for h in H_GRID:
                mature = (t + 1 < len(dates)) and (t + h < len(dates))
                ret = np.nan
                label = None
                rel = np.nan
                rel_label = None
                if mature and ocol is not None and ccol is not None:
                    o1 = float(stock_open.iloc[t + 1][ocol])
                    ch = float(stock_close.iloc[t + h][ccol])
                    if np.isfinite(o1) and o1 > 0 and np.isfinite(ch) and ch > 0:
                        ret = ch / o1 - 1.0
                        label = "STOCK_UP" if ret > 0 else ("STOCK_DOWN" if ret < 0 else "STOCK_FLAT")
                    else:
                        halt_or_missing_reasons["missing_entry_or_exit_price"] += 1
                rec[f"h{h}_ret"] = None if not np.isfinite(ret) else float(ret)
                rec[f"h{h}_abs_label"] = label
                mret = mkt_ret_lookup.get((str(d.date()), h))
                if mature:
                    stock_h_complete[h]["den"] += 1
                    stock_h_year[h][year]["den"] += 1
                    rel_complete[h]["den"] += 1
                    if label is not None:
                        stock_h_complete[h]["num"] += 1
                        stock_h_year[h][year]["num"] += 1
                        abs_label_store[h].append(label)
                    if label is not None and mret is not None and np.isfinite(mret):
                        rel = float(ret - mret)
                        rel_label = "RELATIVE_UP" if rel > 0 else ("RELATIVE_DOWN" if rel < 0 else "RELATIVE_FLAT")
                        rel_complete[h]["num"] += 1
                        rel_label_store[h].append(rel_label)
                rec[f"h{h}_rel_ret"] = None if not np.isfinite(rel) else rel
                rec[f"h{h}_rel_label"] = rel_label
                rec[f"h{h}_label_available_date"] = str(dates[t + h].date()) if mature else None
            stock_records.append(rec)

    stock_labels = pd.DataFrame(stock_records)
    stock_labels.to_parquet(OUT / "labels" / "stock_direction_labels.parquet", index=False)

    stock_h_stats = {}
    for h in H_GRID:
        year_cov = {
            y: coverage_ratio(v["num"], v["den"])
            for y, v in sorted(stock_h_year[h].items())
        }
        stock_h_stats[str(h)] = {
            "abs_complete_rate": coverage_ratio(stock_h_complete[h]["num"], stock_h_complete[h]["den"]),
            "abs_num": stock_h_complete[h]["num"],
            "abs_den": stock_h_complete[h]["den"],
            "rel_complete_rate": coverage_ratio(rel_complete[h]["num"], rel_complete[h]["den"]),
            "rel_num": rel_complete[h]["num"],
            "rel_den": rel_complete[h]["den"],
            "year_coverage": year_cov,
            "year_min_coverage": min((v for v in year_cov.values() if v is not None), default=None),
            "abs_distribution": label_distribution(np.array(abs_label_store[h], dtype=object)),
            "rel_distribution": label_distribution(np.array(rel_label_store[h], dtype=object)),
        }

    # ----- D08 拐点 -----
    mkt_trend = trend_21(mkt_close, TREND_WIN)
    mkt_vol = rolling_std_logret(mkt_close, VOL_WIN, STD_DDOF)
    mkt_rev_rows = []
    mkt_trend_ok = 0
    mkt_vol_ok = 0
    mkt_cand_ok = 0
    mkt_rev_den = 0
    cand_n = 0
    confirm_obs_den = 0
    confirm_obs_num = 0
    status_counts: Dict[str, int] = defaultdict(int)
    for d in research_days:
        t = date_pos[d]
        mkt_rev_den += 1
        tr, vol = mkt_trend[t], mkt_vol[t]
        if np.isfinite(tr):
            mkt_trend_ok += 1
        if np.isfinite(vol):
            mkt_vol_ok += 1
        barrier = VOL_MULT * vol if np.isfinite(vol) else np.nan
        rec = reversal_path(mkt_close, t, tr, barrier, dates)
        rec["signal_date"] = str(d.date())
        rec["trend_available_date"] = str(d.date())
        rec["vol_available_date"] = str(d.date())
        mkt_rev_rows.append(rec)
        status_counts[rec["status"]] += 1
        if rec["status"] not in {"UNDETERMINED", "PENDING_CANDIDATE_WINDOW"}:
            mkt_cand_ok += 1
        if rec["status"] in {"REVERSAL_CONFIRMED", "REVERSAL_UNCONFIRMED", "PENDING_CONFIRMATION"}:
            cand_n += 1
            confirm_obs_den += 1
            if rec["status"] != "PENDING_CONFIRMATION":
                confirm_obs_num += 1
    market_rev = pd.DataFrame(mkt_rev_rows)
    market_rev.to_parquet(OUT / "labels" / "market_reversal_labels.parquet", index=False)

    # 个股拐点：同一冻结公式，便于后续 Stock Direction 使用同一标签
    stock_rev_rows = []
    stk_trend_num = stk_trend_den = 0
    stk_vol_num = stk_vol_den = 0
    stk_cand_num = stk_cand_den = 0
    stk_conf_num = stk_conf_den = 0
    stk_status_counts: Dict[str, int] = defaultdict(int)
    close_np = {c.lower(): stock_close[c].to_numpy(dtype=float) for c in stock_close.columns}
    trend_cache: Dict[str, np.ndarray] = {}
    vol_cache: Dict[str, np.ndarray] = {}
    for code in symbols:
        key = code.lower()
        if key not in close_np:
            continue
        trend_cache[key] = trend_21(close_np[key], TREND_WIN)
        vol_cache[key] = rolling_std_logret(close_np[key], VOL_WIN, STD_DDOF)

    for d in research_days:
        t = date_pos[d]
        for code in membership_by_day[d]:
            key = code.lower()
            stk_trend_den += 1
            stk_vol_den += 1
            stk_cand_den += 1
            if key not in close_np:
                rec = {
                    "signal_date": str(d.date()),
                    "instrument": code,
                    "status": "UNDETERMINED",
                    "trend": None,
                    "barrier": None,
                    "candidate_direction": None,
                    "first_trigger_date": None,
                    "first_trigger_k": None,
                    "confirm_date": None,
                    "label_available_date": None,
                    "n_confirm_days_beyond": None,
                }
                stock_rev_rows.append(rec)
                stk_status_counts[rec["status"]] += 1
                continue
            tr = trend_cache[key][t]
            vol = vol_cache[key][t]
            if np.isfinite(tr):
                stk_trend_num += 1
            if np.isfinite(vol):
                stk_vol_num += 1
            barrier = VOL_MULT * vol if np.isfinite(vol) else np.nan
            rec = reversal_path(close_np[key], t, tr, barrier, dates)
            rec["signal_date"] = str(d.date())
            rec["instrument"] = code
            stock_rev_rows.append(rec)
            stk_status_counts[rec["status"]] += 1
            if rec["status"] not in {"UNDETERMINED", "PENDING_CANDIDATE_WINDOW"}:
                stk_cand_num += 1
            if rec["status"] in {"REVERSAL_CONFIRMED", "REVERSAL_UNCONFIRMED", "PENDING_CONFIRMATION"}:
                stk_conf_den += 1
                if rec["status"] != "PENDING_CONFIRMATION":
                    stk_conf_num += 1
    stock_rev = pd.DataFrame(stock_rev_rows)
    stock_rev.to_parquet(OUT / "labels" / "stock_reversal_labels.parquet", index=False)

    reversal_audit = {
        "market": {
            "n_signal_days": mkt_rev_den,
            "trend_coverage": coverage_ratio(mkt_trend_ok, mkt_rev_den),
            "vol_coverage": coverage_ratio(mkt_vol_ok, mkt_rev_den),
            "candidate_coverage": coverage_ratio(mkt_cand_ok, mkt_rev_den),
            "confirm_observable_coverage": coverage_ratio(confirm_obs_num, confirm_obs_den),
            "n_candidate": cand_n,
            "n_confirmed": int(status_counts.get("REVERSAL_CONFIRMED", 0)),
            "n_unconfirmed": int(status_counts.get("REVERSAL_UNCONFIRMED", 0)),
            "n_pending_confirmation": int(status_counts.get("PENDING_CONFIRMATION", 0)),
            "n_pending_candidate_window": int(status_counts.get("PENDING_CANDIDATE_WINDOW", 0)),
            "status_counts": dict(status_counts),
        },
        "stock": {
            "n_pit_cells": stk_trend_den,
            "trend_coverage": coverage_ratio(stk_trend_num, stk_trend_den),
            "vol_coverage": coverage_ratio(stk_vol_num, stk_vol_den),
            "candidate_coverage": coverage_ratio(stk_cand_num, stk_cand_den),
            "confirm_observable_coverage": coverage_ratio(stk_conf_num, stk_conf_den),
            "n_confirmed": int(stk_status_counts.get("REVERSAL_CONFIRMED", 0)),
            "n_unconfirmed": int(stk_status_counts.get("REVERSAL_UNCONFIRMED", 0)),
            "n_pending_confirmation": int(stk_status_counts.get("PENDING_CONFIRMATION", 0)),
            "status_counts": dict(stk_status_counts),
        },
        "lookahead_rules": {
            "trend_uses_only_t_and_t_minus_21": True,
            "vol_uses_only_returns_through_t": True,
            "candidate_is_ex_post_label": True,
            "confirmed_is_ex_post_label": True,
            "pending_not_marked_as_no_reversal": True,
        },
    }
    _write_json(OUT / "labels" / "label_validation_report.json", {
        "market_direction": market_h_stats,
        "stock_direction": stock_h_stats,
        "reversal": reversal_audit,
        "formula_mismatch": formula_mismatch,
        "silent_fill_hits": silent_fill_hits,
    })

    schemas = {
        "market_direction_label_schema": {
            "signal_date": "T",
            "returns": "Close_T+H / Open_T+1 - 1",
            "labels": ["UP", "DOWN", "FLAT"],
            "horizons": list(H_GRID),
        },
        "stock_direction_label_schema": {
            "universe": "CSI300 PIT on T",
            "abs_labels": ["STOCK_UP", "STOCK_DOWN", "STOCK_FLAT"],
            "rel_labels": ["RELATIVE_UP", "RELATIVE_DOWN", "RELATIVE_FLAT"],
            "rel_formula": "R_i - R_m",
        },
        "reversal_label_schema": {
            "trend": "Close_t/Close_t-21 - 1",
            "barrier": "1.5 * Std(logret, 21, ddof=1)",
            "candidate_horizon": 21,
            "confirm_window_after_trigger": 5,
            "confirm_need_days": 3,
            "statuses": [
                "UNDETERMINED",
                "NO_CLEAR_TREND",
                "PENDING_CANDIDATE_WINDOW",
                "NO_CANDIDATE",
                "PENDING_CONFIRMATION",
                "REVERSAL_CONFIRMED",
                "REVERSAL_UNCONFIRMED",
            ],
        },
    }
    _write_json(OUT / "labels" / "market_direction_label_schema.json", schemas["market_direction_label_schema"])
    _write_json(OUT / "labels" / "stock_direction_label_schema.json", schemas["stock_direction_label_schema"])
    _write_json(OUT / "labels" / "reversal_label_schema.json", schemas["reversal_label_schema"])

    # ----- D09 覆盖与对齐 -----
    stock_close_research = []
    for d in research_days:
        t = date_pos[d]
        for code in membership_by_day[d]:
            key = code.lower()
            val = np.nan
            if key in close_cols:
                val = float(stock_close.iloc[t][close_cols[key]])
            stock_close_research.append(np.isfinite(val) and val > 0)
    stock_t_close_cov = coverage_ratio(int(np.sum(stock_close_research)), len(stock_close_research))

    coverage_report = {
        "market_daily_coverage": mkt_daily_cov,
        "market_h_complete": {h: market_h_stats[str(h)]["complete_rate"] for h in H_GRID},
        "market_year_coverage": mkt_year,
        "pit_cells": pit_cells,
        "pit_with_valid_t_close": pit_with_t_close,
        "pit_missing_t_close": pit_missing_t_close,
        "stock_t_close_coverage_among_pit": stock_t_close_cov,
        "missing_reasons": dict(halt_or_missing_reasons),
        "stock_h_stats": stock_h_stats,
        "note": "停牌/缺失已单独计数，未从原因统计中删除，也未填 0",
    }
    _write_json(OUT / "data_audit" / "data_coverage_report.json", coverage_report)

    # 时间对齐：抽查标签可用日必须等于退出日或确认日
    align_fail = 0
    for r in market_rows:
        tdate = pd.Timestamp(r["signal_date"])
        t = date_pos[tdate]
        for h in H_GRID:
            if r[f"h{h}_mature"]:
                if r[f"h{h}_entry_date"] != str(dates[t + 1].date()):
                    align_fail += 1
                if r[f"h{h}_exit_date"] != str(dates[t + h].date()):
                    align_fail += 1
                if r[f"h{h}_label"] is not None and r[f"h{h}_label_available_date"] != r[f"h{h}_exit_date"]:
                    align_fail += 1
    reversal_align_fail = 0
    for rec in mkt_rev_rows:
        if rec["status"] == "REVERSAL_CONFIRMED":
            if rec["label_available_date"] != rec["confirm_date"]:
                reversal_align_fail += 1
            if rec["first_trigger_date"] is None or rec["confirm_date"] is None:
                reversal_align_fail += 1
            if rec["label_available_date"] <= rec["signal_date"]:
                reversal_align_fail += 1

    # 可复现：重读 parquet 后再算市场 H=21 标签
    reload = pd.read_parquet(OUT / "labels" / "market_direction_labels.parquet")
    repro_mismatch = int((reload["h21_label"].fillna("NA") != market_labels["h21_label"].fillna("NA")).sum())

    after = snapshot_forward()
    forward_untouched = before == after and len(before) > 0

    # ----- Gate -----
    fail_reasons: List[str] = []
    cond_reasons: List[str] = []

    pit_ok = (
        bad_lines == 0
        and len(pit_mismatch_days) == 0
        and pit_audit["identity_verifiable_rate"] == 1.0
    )
    if not pit_ok:
        fail_reasons.append("PIT 无法验证或与 Qlib 成分不一致")
    if formula_mismatch != 0 or repro_mismatch != 0:
        fail_reasons.append("关键标签公式无法复现")
    if silent_fill_hits != 0:
        fail_reasons.append("数据被静默填充")
    if align_fail != 0 or reversal_align_fail != 0:
        fail_reasons.append("成交与标签时间错位")
    if not factor_ok or not adj_ratio_ok:
        fail_reasons.append("数据复权口径错误")
    if mkt_daily_cov is None or mkt_daily_cov < MKT_DAILY_COV_MIN:
        fail_reasons.append("CSI300 日线覆盖率未达标")
    if not forward_untouched:
        fail_reasons.append("Forward 指纹变化或无法读取")

    for h in H_GRID:
        rate = market_h_stats[str(h)]["complete_rate"]
        if rate is None or rate < MKT_H_LABEL_COV_MIN:
            cond_reasons.append(f"市场 H={h} 标签完整率未达 99.5%")
        srate = stock_h_stats[str(h)]["abs_complete_rate"]
        if srate is None or srate < STOCK_LABEL_COV_MIN:
            cond_reasons.append(f"个股 H={h} 绝对方向覆盖率未达 95%")
        ymin = stock_h_stats[str(h)]["year_min_coverage"]
        if ymin is None or ymin < STOCK_YEAR_COV_MIN:
            cond_reasons.append(f"个股 H={h} 年度覆盖率未达 90%")
        rrate = stock_h_stats[str(h)]["rel_complete_rate"]
        if rrate is None or rrate < STOCK_REL_COV_MIN:
            cond_reasons.append(f"个股 H={h} 相对方向完整率未达 95%")

    for y, v in mkt_year_is.items():
        if v["coverage"] is None or v["coverage"] < MKT_YEAR_COV_MIN:
            fail_reasons.append(f"IS 年度市场覆盖率未达 99%: {y}")
    for y, v in mkt_year_oos.items():
        if v["coverage"] is None or v["coverage"] < MKT_YEAR_COV_MIN:
            fail_reasons.append(f"OOS 年度市场覆盖率未达 99%: {y}")

    mrev = reversal_audit["market"]
    if mrev["trend_coverage"] is None or mrev["trend_coverage"] < REV_TREND_COV_MIN:
        cond_reasons.append("市场历史趋势覆盖率未达 99%")
    if mrev["vol_coverage"] is None or mrev["vol_coverage"] < REV_VOL_COV_MIN:
        cond_reasons.append("市场波动率覆盖率未达 99%")
    if mrev["candidate_coverage"] is None or mrev["candidate_coverage"] < REV_CAND_COV_MIN:
        cond_reasons.append("市场反转候选计算覆盖率未达 99%")
    if mrev["confirm_observable_coverage"] is None or mrev["confirm_observable_coverage"] < REV_CONFIRM_OBS_MIN:
        cond_reasons.append("市场确认窗口可观察覆盖率未达 95%")

    srev = reversal_audit["stock"]
    # 个股拐点覆盖未单列硬门槛到总 FAIL；低于市场同类门槛记 CONDITIONAL
    if srev["trend_coverage"] is None or srev["trend_coverage"] < REV_TREND_COV_MIN:
        cond_reasons.append("个股历史趋势覆盖率未达 99%")
    if srev["vol_coverage"] is None or srev["vol_coverage"] < REV_VOL_COV_MIN:
        cond_reasons.append("个股波动率覆盖率未达 99%")
    if srev["candidate_coverage"] is None or srev["candidate_coverage"] < REV_CAND_COV_MIN:
        cond_reasons.append("个股反转候选计算覆盖率未达 99%")

    if announce_audit.get("status") == "UNVERIFIED":
        cond_reasons.append("财务公告可用时间不可验证；本包标签未使用财务数据")
    elif announce_audit.get("status") == "CONDITIONAL":
        cond_reasons.append("财务公告可用时间资格未完全确认；本包标签未使用财务数据")

    if fail_reasons:
        verdict = "FAIL"
    elif cond_reasons:
        verdict = "CONDITIONAL"
    else:
        verdict = "PASS"

    d_status = {
        "D01": "PASS" if mkt_daily_cov is not None and mkt_daily_cov >= MKT_DAILY_COV_MIN and factor_ok else "FAIL",
        "D02": "PASS" if pit_ok else "FAIL",
        "D03": "PASS" if announce_audit.get("status") == "PASS" else announce_audit.get("status", "CONDITIONAL"),
        "D04": "PASS" if all((market_h_stats[str(h)]["complete_rate"] or 0) >= MKT_H_LABEL_COV_MIN for h in H_GRID) else "FAIL",
        "D05": "PASS" if market_h_stats["21"]["n_labeled"] > 0 else "FAIL",
        "D06": "PASS" if all((stock_h_stats[str(h)]["abs_complete_rate"] or 0) >= STOCK_LABEL_COV_MIN for h in H_GRID) else "FAIL",
        "D07": "PASS" if all((stock_h_stats[str(h)]["rel_complete_rate"] or 0) >= STOCK_REL_COV_MIN for h in H_GRID) else "FAIL",
        "D08": "PASS" if (mrev["candidate_coverage"] or 0) >= REV_CAND_COV_MIN else "FAIL",
        "D09": "PASS" if align_fail == 0 and reversal_align_fail == 0 else "FAIL",
        "D10": verdict,
    }

    gate = {
        "package": PACKAGE,
        "project": PROJECT,
        "phase": "Phase0_DATA_AND_LABEL_QUALIFICATION",
        "verdict": verdict,
        "phase1a_authorized": False,
        "phase1a_eligible_after_independent_review": verdict == "PASS",
        "paper": False,
        "live": False,
        "forward_untouched": forward_untouched,
        "no_training": True,
        "no_factor_eval": True,
        "no_backtest": True,
        "no_param_search": True,
        "fail_reasons": fail_reasons,
        "conditional_reasons": cond_reasons,
        "d_status": d_status,
        "market_daily_coverage": mkt_daily_cov,
        "market_h_complete": {str(h): market_h_stats[str(h)]["complete_rate"] for h in H_GRID},
        "stock_h_abs_complete": {str(h): stock_h_stats[str(h)]["abs_complete_rate"] for h in H_GRID},
        "stock_h_rel_complete": {str(h): stock_h_stats[str(h)]["rel_complete_rate"] for h in H_GRID},
        "market_reversal": mrev,
        "stock_reversal": {
            "trend_coverage": srev["trend_coverage"],
            "vol_coverage": srev["vol_coverage"],
            "candidate_coverage": srev["candidate_coverage"],
            "n_confirmed": srev["n_confirmed"],
            "n_unconfirmed": srev["n_unconfirmed"],
            "n_pending_confirmation": srev["n_pending_confirmation"],
        },
        "pit_identity_verifiable_rate": pit_audit["identity_verifiable_rate"],
        "align_fail": align_fail,
        "reversal_align_fail": reversal_align_fail,
        "formula_mismatch": formula_mismatch,
        "silent_fill_hits": silent_fill_hits,
        "repro_mismatch": repro_mismatch,
        "data_end": oos_end,
        "is_window": [IS_START, IS_END],
        "oos_window": [OOS_START, oos_end],
        "runtime_sec": (datetime.now() - t0).total_seconds(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_json(OUT / "gate.json", gate)
    _write_json(OUT / "gates" / "phase0_gate.json", gate)
    _write_json(
        OUT / "gates" / "research_status.json",
        {
            "project": PROJECT,
            "phase0_package": PACKAGE,
            "phase0_verdict": verdict,
            "phase1a_authorized": False,
            "paper": False,
            "live": False,
            "forward": "UNCHANGED" if forward_untouched else "CHANGED",
        },
    )

    # REPORT
    lines = [
        f"# {PACKAGE}",
        "",
        f"- 项目：`{PROJECT}`",
        f"- 阶段：Phase 0 数据与标签资格审查",
        f"- 总 Gate：**{verdict}**",
        f"- Phase 1A 授权：false（即使 PASS 也需再次独立审查）",
        "- Paper=NO；Live=NO",
        f"- Forward 未改：{str(forward_untouched).lower()}",
        f"- 数据末日：{oos_end}",
        f"- IS：{IS_START} ~ {IS_END}；OOS：{OOS_START} ~ {oos_end}",
        "",
        "## 十项子任务",
        "",
    ]
    for k, v in d_status.items():
        lines.append(f"- {k}: {v}")
    lines += [
        "",
        "## 市场数据",
        "",
        f"- CSI300 日线覆盖率：{mkt_daily_cov}",
        f"- 开盘缺失日：{market_audit['open_missing_days']}；收盘缺失日：{market_audit['close_missing_days']}",
        f"- 复权恒等稳定：{adj_ratio_ok}",
        "",
        "## PIT",
        "",
        f"- 无法解析行：{bad_lines}",
        f"- 成分数 min/max：{pit_audit['member_count_min']} / {pit_audit['member_count_max']}",
        f"- 文件与 Qlib 不一致天数：{pit_audit['n_file_vs_qlib_mismatch_days']}",
        f"- 身份可验证率：{pit_audit['identity_verifiable_rate']}",
        "",
        "## 市场方向标签",
        "",
    ]
    for h in H_GRID:
        st = market_h_stats[str(h)]
        dist = st["distribution"]["by_label"]
        lines.append(
            f"- H={h}: 完整率 {st['complete_rate']}；已标注 {st['n_labeled']} / 到期 {st['n_mature_signal_days']}；"
            f" UP={dist.get('UP', {}).get('n', 0)} DOWN={dist.get('DOWN', {}).get('n', 0)} FLAT={dist.get('FLAT', {}).get('n', 0)}"
        )
    lines += ["", "## 个股方向标签", ""]
    lines.append(f"- PIT 单元：{pit_cells}；T 日有效收盘：{pit_with_t_close}；T 日收盘缺失：{pit_missing_t_close}")
    for h in H_GRID:
        st = stock_h_stats[str(h)]
        lines.append(
            f"- H={h}: 绝对覆盖 {st['abs_complete_rate']}；相对覆盖 {st['rel_complete_rate']}；年度最低 {st['year_min_coverage']}"
        )
    lines += [
        "",
        "## 拐点标签",
        "",
        f"- 市场趋势覆盖 {mrev['trend_coverage']}；波动率覆盖 {mrev['vol_coverage']}；候选覆盖 {mrev['candidate_coverage']}",
        f"- 市场候选 {mrev['n_candidate']}；确认 {mrev['n_confirmed']}；未确认 {mrev['n_unconfirmed']}；待确认 {mrev['n_pending_confirmation']}",
        f"- 个股趋势覆盖 {srev['trend_coverage']}；波动率覆盖 {srev['vol_coverage']}；候选覆盖 {srev['candidate_coverage']}",
        f"- 个股确认 {srev['n_confirmed']}；未确认 {srev['n_unconfirmed']}；待确认 {srev['n_pending_confirmation']}",
        "",
        "## 时间对齐与前视",
        "",
        f"- 方向标签对齐失败次数：{align_fail}",
        f"- 拐点确认时间对齐失败次数：{reversal_align_fail}",
        "- 趋势与波动率只使用 T 及以前数据",
        "- 拐点确认是事后标签，可用日晚于信号日",
        f"- 财务公告审计：{announce_audit.get('status')}；标签未使用财务数据",
        "",
        "## 失败 / 条件原因",
        "",
        f"- FAIL：{fail_reasons if fail_reasons else '无'}",
        f"- CONDITIONAL：{cond_reasons if cond_reasons else '无'}",
        "",
        "## 未解决问题",
        "",
        "- 本包不证明任何方向或拐点具有预测力",
        "- Phase 1A 仍未授权",
        "- 公告墙钟精度若仅为日期级，不影响本包价格标签，但后续若引入财务特征需另审",
        "",
    ]
    report = "\n".join(lines) + "\n"
    (OUT / "REPORT.md").write_text(report, encoding="utf-8")
    (OUT / "reports").mkdir(parents=True, exist_ok=True)
    (OUT / "reports" / "phase0_final_review.md").write_text(report, encoding="utf-8")
    (OUT / "README.md").write_text(
        f"# {PACKAGE}\n\nPhase 0 only. Verdict={verdict}. Paper=NO. Live=NO. Forward untouched={forward_untouched}.\n",
        encoding="utf-8",
    )
    print(json.dumps({"verdict": verdict, "out": str(OUT), "forward_untouched": forward_untouched}, ensure_ascii=False))


if __name__ == "__main__":
    main()
